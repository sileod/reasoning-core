from itertools import product

from greenery import parse as gparse

import reasoning_core.tasks.regex as regex_module
from reasoning_core.tasks.regex import (
    RegexReasoning,
    RegexReasoningConfig,
    _distinct_equivalent_rendering,
    _reduced_union_superset,
)


def test_equivalent_rendering_is_distinct_and_semantically_equal():
    regex = "(a|b)c"
    fsm = gparse(regex).to_fsm()
    equivalent = _distinct_equivalent_rendering(regex, fsm)

    assert equivalent != regex
    assert fsm.equivalent(gparse(equivalent).to_fsm())


def test_reduced_superset_does_not_embed_source_union_arm():
    regex = "a|b"
    fsm = gparse(regex).to_fsm()
    superset = _reduced_union_superset(regex, fsm, "c")

    assert regex not in superset
    assert fsm.issubset(gparse(superset).to_fsm())
    assert not fsm.equivalent(gparse(superset).to_fsm())


def _assert_stored_answer_is_shortlex_minimum(monkeypatch, regex_a, regex_b, alphabet):
    fa, fb = gparse(regex_a).to_fsm(), gparse(regex_b).to_fsm()
    monkeypatch.setattr(regex_module, "_sample_pair", lambda *args: (regex_a, fa, regex_b, fb))
    monkeypatch.setattr(regex_module.random, "choice", lambda choices: "distinguishing")
    task = RegexReasoning(RegexReasoningConfig(n_alpha=len(alphabet)))

    entry = task.generate_entry()
    witnesses = [
        "".join(chars)
        for length in range(len(entry.answer) + 1)
        for chars in product(alphabet, repeat=length)
        if fa.accepts("".join(chars)) != fb.accepts("".join(chars))
    ]

    assert entry.answer == min(witnesses, key=lambda word: (len(word), word))


def test_distinguishing_answer_is_lexicographically_first_shortest(monkeypatch):
    _assert_stored_answer_is_shortlex_minimum(monkeypatch, "b|c", "a", "abc")


def test_distinguishing_answer_is_nonempty(monkeypatch):
    fa, fb = gparse("a*").to_fsm(), gparse("a+").to_fsm()
    monkeypatch.setattr(
        regex_module, "_sample_pair", lambda *args: ("a*", fa, "a+", fb)
    )
    monkeypatch.setattr(regex_module.random, "choice", lambda choices: "distinguishing")

    task = RegexReasoning(RegexReasoningConfig(n_alpha=2))

    assert task.generate_entry() is None


def test_yes_and_no_pairs_are_drawn_alike():
    regex_module.random.seed(0)
    task, longer = RegexReasoning(), {"Yes": [], "No": []}
    while min(map(len, longer.values())) < 80:
        entry = task.generate_example(max_tokens=0)
        meta = entry.metadata
        if meta.qtype == "distinguishing":
            continue
        a, b = gparse(meta.regex_a).to_fsm(), gparse(meta.regex_b).to_fsm()
        true = a.equivalent(b) if meta.qtype == "equivalence" else a.issubset(b)
        assert entry.answer == ("Yes" if true else "No")
        if meta.qtype == "containment":  # B was a union, longer than A, only when the answer was Yes
            longer[entry.answer].append(len(meta.regex_b) > len(meta.regex_a) + 3)
    rate = {k: sum(v) / len(v) for k, v in longer.items()}
    assert abs(rate["Yes"] - rate["No"]) < 0.3, rate


def test_no_quantifier_with_two_readings():
    regex_module.random.seed(0)
    for level in (0, 4):
        for _ in range(60):
            meta = RegexReasoning().generate_example(level=level, max_tokens=0).metadata
            assert "+?" not in meta.regex_a + meta.regex_b
    regex, fsm = "(a+)?b?", gparse("(a+)?b?").to_fsm()
    assert all("+?" not in regex_module._near_miss(regex, fsm)[0] for _ in range(50))
    regex, fsm = "a+b*?", gparse("a+b*?").to_fsm()  # "*" -> "+" would give "b+?"
    assert all("+?" not in regex_module._near_miss(regex, fsm)[0] for _ in range(50))
