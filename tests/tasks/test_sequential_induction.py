import json

from reasoning_core.tasks.sequential_induction import (
    Sequence,
    SequenceConfig,
    SequentialInduction,
    candidate_bank,
    candidate_index,
    identify_fast,
    identify_online,
    parse_formula,
    poly_to_string,
    rollout_prefix,
)


def test_sequence_parses_and_evaluates_string_recurrence():
    sequence = Sequence("U[n - 1] + 1", initial_elem=[3])

    assert sequence.n_first_elem(5) == [3, 4, 5, 6, 7]


def test_candidate_bank_uses_ast_shortlex_canonical_form():
    polynomial = parse_formula("n + 1", recurrence_depth=0)
    bank = candidate_bank(0, max_cost=3)

    assert bank[candidate_index(0, max_cost=3)[polynomial]].syntax == "(1 + n)"


def test_polynomial_answer_is_compact_and_canonical():
    polynomial = parse_formula("((8 + 9) * n) + -9", recurrence_depth=0)

    assert poly_to_string(polynomial) == "17 * n - 9"


def test_identification_accepts_unique_minimum_cost_polynomial():
    polynomial = parse_formula("n", recurrence_depth=0)

    identification, reason = identify_online(
        polynomial,
        initial_terms=(),
        recurrence_depth=0,
        min_visible=2,
        max_visible=4,
        max_cost=3,
    )

    assert reason == "accepted"
    assert identification.candidate.syntax == "n"
    assert identification.terms == (0, 1)


def test_fast_identification_matches_exhaustive_check():
    # Small starts make trajectories coincide, so ambiguous and late (> min_visible) cases both occur.
    import random

    rng = random.Random(0)
    for degree in (0, 1):
        bank = candidate_bank(degree, max_cost=5)
        outcomes = set()
        for _ in range(80):
            poly = bank[rng.randrange(len(bank))].poly
            initial = tuple(rng.randint(-2, 2) for _ in range(degree))
            min_visible = degree + rng.randint(1, 3)
            args = (poly, initial, degree, min_visible, min_visible + 6, 5, 15)
            fast, slow = identify_fast(*args)[0], identify_online(*args)[0]
            assert (fast is None) == (slow is None)
            if fast is not None:
                assert (fast.n_visible, fast.terms) == (slow.n_visible, slow.terms)
                outcomes.add(fast.n_visible - min_visible)
        assert len(outcomes) > 1


def test_rollout_retains_prefix_before_explosion():
    polynomial = parse_formula("U[n - 1] * U[n - 1]", recurrence_depth=1)

    assert rollout_prefix(polynomial, (10,), 1, 5, max_digits=3) == (10, 100)


def test_generated_entry_is_json_serializable_and_self_scoring(tmp_path):
    config = SequenceConfig(
        recurrence_depth=0,
        canonical_max_cost=3,
        uniqueness_cache_dir=str(tmp_path),
        max_generation_attempts=100,
    )
    task = SequentialInduction(config)

    entry = task.generate_entry()

    json.dumps(dict(entry.metadata))
    assert task.score_answer(entry.answer, entry) == 1.0
    assert "Initial terms:" not in task.render_prompt(entry.metadata)


def test_scoring_accepts_equivalent_rhs_and_optional_equation_prefix():
    task = SequentialInduction(SequenceConfig(recurrence_depth=0, canonical_max_cost=7))
    entry = type("Entry", (), {
        "answer": "-16 * n + 28",
        "metadata": {"degree of recursion": 0, "canonical max cost": 7},
    })()

    assert task.score_answer("28 - 16*n", entry) == 1.0
    assert task.score_answer("U[n] = 28 - 16*n", entry) == 1.0
    assert task.score_answer("28 - 15*n", entry) == 0.0

    coefficient_entry = type("Entry", (), {
        "answer": "-486 * n",
        "metadata": {"degree of recursion": 0, "canonical max cost": 7},
    })()
    assert task.score_answer("-486n", coefficient_entry) == 1.0


def test_scoring_rejects_code_execution_payloads(tmp_path):
    task = SequentialInduction(SequenceConfig(recurrence_depth=1, canonical_max_cost=7))
    entry = type("Entry", (), {
        "answer": "U[n - 1] + 1",
        "metadata": {"degree of recursion": 1, "canonical max cost": 7},
    })()
    marker = tmp_path / "pwned"

    payloads = [
        f"__import__('os').system('touch {marker}')",
        f"__import__('pathlib').Path('{marker}').touch()",
        "open('/tmp/pwned', 'w').write('x')",
        "exec('import os')",
        "().__class__.__bases__[0].__subclasses__()",
        "lambda: 1",
        "n if n else 1",
        "U[n - 1] + 1; import os",
    ]
    for payload in payloads:
        assert task.score_answer(payload, entry) == 0.0, payload
    assert not marker.exists()

    assert task.score_answer("U[n - 1] + 1", entry) == 1.0
    assert task.score_answer("U[n] = U[n - 1] + 1", entry) == 1.0
    assert task.score_answer("1 + U[n-1]", entry) == 1.0


def test_verify_rejects_code_execution_payloads(tmp_path):
    task = SequentialInduction(SequenceConfig(recurrence_depth=1, canonical_max_cost=7))
    marker = tmp_path / "pwned"
    gold = "U[n - 1] + 1"

    payloads = [
        f"__import__('os').system('touch {marker}')",
        f"__import__('pathlib').Path('{marker}').touch()",
        "open('/tmp/pwned', 'w').write('x')",
        "exec('import os')",
        "().__class__.__bases__[0].__subclasses__()",
        "lambda: 1",
        "n if n else 1",
    ]
    for payload in payloads:
        assert task.verify(payload, gold) is False, payload
    assert not marker.exists()

    assert task.verify("U[n - 1] + 1", gold) is True
    assert task.verify("1 + U[n-1]", gold) is True
