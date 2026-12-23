import random

from easydict import EasyDict as edict
from nltk import CFG

from reasoning_core.tasks.grammar import (
    GrammarConfig,
    ParsingDerivation,
    grammar_text,
    labeled_rules,
)
from reasoning_core.template import Entry


def test_parsing_derivation_soft_score():
    entry = Entry(edict(labeled_g="R0: S -> A B\nR1: A -> 'a'\nR2: B -> 'b'"), "R0 R1 R2")
    task = ParsingDerivation()

    assert task.score_answer("Rules: R0, R1 R2", entry) == 1.0
    assert task.score_answer("R0 R2", entry) == 1 / 3
    assert task.score_answer("R0 R1 R2 R2", entry) == 3 / 4
    assert task.score_answer("R1 R2 R0", entry) == 0.0
    assert task.score_answer("not R0 R1 R2", entry) == 0.0  # only rule labels count as an answer


def test_parsing_derivation_uses_shorter_defaults():
    config = ParsingDerivation().config
    assert (config.target_num_rules, config.min_prod_depth, config.max_prod_depth, config.max_tokens) == (8, 3, 5, 12)

    config.set_level(6)
    assert (config.target_num_rules, config.min_prod_depth, config.max_prod_depth, config.max_tokens) == (14, 6, 11, 24)


def test_grammar_rendering_supports_configured_bnf_operator():
    grammar = CFG.fromstring("S -> A\nA -> 'a'")

    arrow = grammar_text(grammar, GrammarConfig(bnf_operator_prob=0))
    definition = grammar_text(grammar, GrammarConfig(bnf_operator_prob=1))

    assert " -> " in arrow and " ::= " not in arrow
    assert " ::= " in definition and " -> " not in definition
    assert GrammarConfig().bnf_operator_prob == 0.5


def test_labeled_rules_map_bnf_style_back_to_productions():
    rendered, labels = labeled_rules(edict(g="S ::= A\nA ::= 'a'"))

    assert "::=" in rendered
    assert set(labels) == {"S -> A", "A -> 'a'"}


def test_a_derivation_needs_a_choice():
    random.seed(0)
    task = ParsingDerivation()
    for _ in range(15):
        entry = task.generate_example(level=1, max_tokens=0)
        heads = [line.split()[1] for line in entry.metadata.labeled_g.splitlines()]
        rules = dict(zip((line.split(":")[0] for line in entry.metadata.labeled_g.splitlines()), heads))
        assert any(heads.count(rules[label]) > 1 for label in entry.answer.split())
