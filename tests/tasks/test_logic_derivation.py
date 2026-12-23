from reasoning_core import get_task, list_tasks, score_answer
from reasoning_core.template import Entry
from reasoning_core.tasks.logic_depth import Atom, PredSig, Rule, Theory, chase, render
from reasoning_core.tasks.logic_derivation import atom_code, canonical_trace, shortest_traces


def unary_theory(facts, rules):
    preds = {atom.pred for atom in facts}
    preds |= {
        atom.pred
        for rule in rules
        for atom in (*rule.body, rule.head)
        if isinstance(atom, Atom)
    }
    return Theory(
        facts=facts,
        rules=rules,
        denials=[],
        pred_sigs={p: PredSig(p, ("person",)) for p in preds},
        entities={"person": ("alice",)},
    )


def test_canonical_trace_is_forward_and_uses_step_references():
    x = ("alice",)
    a, b, c, target = [Atom(p, x) for p in ("a", "b", "c", "target")]
    theory = unary_theory(
        [a, b],
        [Rule((a,), c), Rule((c, b), target)],
    )
    res = chase(theory)
    _, source, _ = render(theory)
    trace = canonical_trace(theory, res, source, target)

    assert trace.unique
    assert trace.depth == 2
    assert trace.size == 2
    assert trace.answer == (
        "2: 0 => alice is c\n"
        "3: @0 1 => alice is target"
    )


def test_canonical_trace_optimizes_proof_dag_steps_with_sharing():
    x = ("alice",)
    a, b, shared, left, right, u, v, target = [
        Atom(p, x)
        for p in ("a", "b", "shared", "left", "right", "u", "v", "target")
    ]
    theory = unary_theory(
        [a, b],
        [
            Rule((a,), shared),
            Rule((shared,), left),
            Rule((shared,), right),
            Rule((a,), u),
            Rule((u,), left),
            Rule((b,), v),
            Rule((v,), right),
            Rule((left, right), target),
        ],
    )
    res = chase(theory)
    _, source, _ = render(theory)
    trace = canonical_trace(theory, res, source, target)

    assert trace.unique
    assert trace.depth == 3
    assert trace.size == 4
    assert trace.answer == (
        "2: 0 => alice is shared\n"
        "3: @0 => alice is left\n"
        "4: @0 => alice is right\n"
        "9: @1 @2 => alice is target"
    )


def test_canonical_trace_rejects_equal_optimal_derivations():
    x = ("alice",)
    a, b, target = [Atom(p, x) for p in ("a", "b", "target")]
    theory = unary_theory(
        [a, b],
        [Rule((a,), target), Rule((b,), target)],
    )
    res = chase(theory)
    _, source, _ = render(theory)
    trace = canonical_trace(theory, res, source, target)

    assert not trace.unique
    assert trace.answer is None
    assert set(trace.traces) == {
        "2: 0 => alice is target",
        "3: 1 => alice is target",
    }


def test_shortest_traces_include_deeper_proofs_of_the_same_length():
    # A chain of four links composes in balanced or sequential order, always in three steps.
    names = ("alice", "bruno", "clara", "david", "elena")
    links = [Atom("r", pair) for pair in zip(names, names[1:])]
    chain = Rule((Atom("r", ("?x", "?y")), Atom("r", ("?y", "?z"))), Atom("r", ("?x", "?z")))
    theory = Theory(links, [chain], [], {"r": PredSig("r", ("person", "person"))}, {"person": names})
    res, (_, source, _) = chase(theory), render(theory)
    target = Atom("r", ("alice", "elena"))
    gold = canonical_trace(theory, res, source, target)

    valid = shortest_traces(theory, res, source, target, gold.size)
    assert gold.unique and gold.depth == 2 and gold.size == 3
    assert gold.answer in valid and len(valid) == 5
    assert shortest_traces(theory, res, source, target, gold.size + 1) is None


def test_negative_atoms_use_compact_bang_notation():
    assert atom_code(Atom("flagged", ("alice",), False)) == "!flagged(alice)"


def test_logic_derivation_registers_generates_and_scores():
    assert "logic_derivation" in list_tasks()
    task = get_task("logic_derivation")
    ex = task.generate_example(max_tokens=0)

    assert ex.answer
    assert "=>" in ex.answer
    assert ex.metadata.target
    assert ex.metadata.proof_depth >= 2
    assert ex.metadata.proof_steps >= ex.metadata.proof_depth
    assert ex.answer in ex.metadata.valid_traces
    assert all(score_answer(trace, ex) == 1 for trace in ex.metadata.valid_traces)
    assert score_answer(ex.answer, ex) == 1
    assert ex.prompt.startswith("Premise:\n0: ")
    assert ex.prompt.endswith(
        "Give a shortest derivation, one `rule: inputs => conclusion` line per step.\n"
        "rule and inputs are premise numbers; an input can also be @k, the conclusion of step k (first step: @0).\n"
        "Word conclusions like the premises."
    )

    spaced = ex.answer.replace(":", " : ").replace("=>", " => ")
    assert task.score_answer(spaced, ex) == 1
    assert task.score_answer(ex.answer + "\n0: 0 => bogus(alice)", ex) == 0

    for i, line in enumerate(ex.answer.splitlines()):
        refs = [token for token in line.split() if token.startswith("@")]
        assert all(int(ref[1:]) < i for ref in refs)


def test_logic_derivation_scoring_tolerates_rewording():
    task = get_task("logic_derivation")
    entry = Entry({}, "2: 0 1 => alice is active\n3: @0 => alice is trusted")

    assert task.score_answer(
        "Rule [2]: premises 0, 1 -> Alice becomes active.\n"
        "3: input @0 → Therefore Alice is trusted.",
        entry,
    ) == 1
    assert task.score_answer(
        "Rule 2: Input 0, 1 => Alice becomes active.\n"
        "Rule: 3: Input @0 => Therefore Alice is trusted.",
        entry,
    ) == 1
    assert task.score_answer(
        "2: 0 => Alice becomes active.\n3: @0 => Alice is trusted.",
        entry,
    ) == 0
    assert task.score_answer("2: 0 1 =>\n3: @0 => trusted", entry) == 0


def test_logic_derivation_scores_conclusions_not_step_order():
    task = get_task("logic_derivation")
    gold = "5: 0 => a is b\n6: 1 => c is not d\n7: @0 @1 => a helps c"
    entry = Entry({}, gold)
    assert task.score_answer(gold, entry) == 1
    assert task.score_answer("6: 1 => C is not d.\n5: 0 => a is b\n7: @1 @0 => a helps c", entry) == 1
    labelled = "\n".join(f"@{i}: {line}" for i, line in enumerate(gold.splitlines()))
    assert task.score_answer(labelled, entry) == 1
    assert task.score_answer("5: 0 => banana\n6: 1 => banana\n7: @0 @1 => banana", entry) == 0
    assert task.score_answer(gold.replace("not ", ""), entry) == 0
    assert task.score_answer("7: @1 @2 => a helps c\n5: 0 => a is b\n6: 1 => c is not d", entry) == 0
