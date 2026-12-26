"""A model answer is untrusted: scoring it must never run code from it (issue #65)."""
import ast
from pathlib import Path

import pytest
import sympy as sp

import reasoning_core
from reasoning_core import get_task
from reasoning_core.tasks.dev.math_inverse import InverseMath
from reasoning_core.tasks.sequential_induction import SequentialInduction
from reasoning_core.utils.safe_parse import safe_parse_expr

TASKS = [
    "sequential_induction", "cluster_seed_evolution", "polynomial_expansion", "differential_form_pullback",
    "geometry_measure", "math_inverse", "planted_witness", "pitch_class_prime_normal_forms",
    "tuple_generating_dependency_chase", "iterated_dominance_elimination", "paragraph_reflow_resync",
]


def fullwidth(text):
    """Python normalises these letters to ASCII in identifiers, so a filter on ASCII names misses them."""
    return "".join(chr(ord(c) + 0xFEE0) for c in text)


@pytest.fixture
def ran(monkeypatch):
    """Records any call that an answer manages to make, through a builtin or through a sympy object."""
    import builtins
    calls = []

    def probe(*args):
        calls.append(args)
        return sp.Integer(1)

    monkeypatch.setattr(builtins, "probe", probe, raising=False)
    monkeypatch.setattr(sp.Basic, "probe", probe, raising=False)
    return calls


@pytest.mark.parametrize("name", TASKS)
def test_scoring_runs_no_code_from_the_answer(name, ran):
    task = InverseMath() if name == "math_inverse" else get_task(name)  # the former is not registered
    entry = task.generate_entry()
    assert task.score_answer(entry.answer, entry) == 1.0
    symbols = ("n", "x", "x0", "pi", "a", "p", "1")
    attacks = ["probe()", "[probe()]", "__import__('builtins').probe()", 'exp("probe()")', "sqrt('probe()')"]
    attacks += [f"{s}.{attr}()" for s in symbols for attr in ("probe", fullwidth("probe"))]
    for attack in attacks:
        for prefix in ("", "U[n] = ", "X = ", "p(x) = ", "a(n) = "):
            assert task.score_answer(prefix + attack, entry) == 0.0, prefix + attack
    assert not ran


def test_sequential_induction_verify_runs_no_code(ran):
    task = SequentialInduction()
    assert task.verify("1 + U[n-1]", "U[n - 1] + 1")
    assert not task.verify("probe()", "U[n - 1] + 1")
    assert not ran


@pytest.mark.parametrize("text", [
    "x.free_symbols", "x." + fullwidth("free") + "()", "().__class__", "(lambda: x)()", "[x for x in (1,)]",
    "x if x else 1", "x or 1", "not x", "x < 1", "f'{x}'", "exp('x')", "sin(x)", "open(x)", "Symbol(x, real=1)",
    "Function(x)(x)", "x, x", "(x := 1)",
])
def test_parser_rejects_everything_but_arithmetic(text):
    with pytest.raises(Exception):
        safe_parse_expr(text, {"x": sp.Symbol("x"), "exp": sp.exp})


def test_parser_agrees_with_sympify_on_arithmetic():
    x, n, U = sp.Symbol("x"), sp.Symbol("n"), sp.IndexedBase("U")
    names = {"x": x, "n": n, "U": U, "exp": sp.exp}
    for text in ("x^2 + 2*x - 1", "-(x + 1)**-2/3", "0.5*x", "exp(-x)*3", "U[n - 1]*n + U[n-2]", "x +\n 1", "y + x"):
        assert safe_parse_expr(text, names) == sp.sympify(text, locals=names), text


def test_no_task_calls_a_raw_sympy_parser_or_eval_on_an_answer():
    """Direct uses inside scoring and parsing functions; go through safe_parse_expr or ast.literal_eval instead."""
    root = Path(reasoning_core.__file__).parent / "tasks"
    found = []
    for path in root.rglob("*.py"):
        if path.name.startswith("test_"):
            continue
        for fn in ast.walk(ast.parse(path.read_text())):
            if not isinstance(fn, ast.FunctionDef):
                continue
            args = {a.arg for a in fn.args.args}
            for call in ast.walk(fn):
                if not (isinstance(call, ast.Call) and call.args):
                    continue
                name = getattr(call.func, "id", None) or getattr(call.func, "attr", None)
                used = {n.id for n in ast.walk(call.args[0]) if isinstance(n, ast.Name)}
                if name in {"eval", "exec", "sympify", "parse_expr"} and used & args & {"answer", "text", "s", "y_pred"}:
                    found.append(f"{path.relative_to(root)}:{call.lineno}")
    assert not found
