import sympy

from reasoning_core.tasks.generated.ua_formal_semantics_r4.cluster_seed_evolution.cluster_seed_evolution import (
    ClusterSeedEvolution,
    _score_rational,
)


def _symbols():
    return [sympy.Symbol(n) for n in ("x0", "x1", "x2", "f0", "f1")]


def test_score_rational_accepts_legitimate_expressions():
    symbols = _symbols()
    assert _score_rational("x0 + x1", "x0 + x1", symbols) == 1.0
    assert _score_rational("x1 + x0", "x0 + x1", symbols) == 1.0
    assert _score_rational("(x0 + 1)/(x1 - f0)", "(x0 + 1)/(x1 - f0)", symbols) == 1.0
    assert _score_rational("x0**2 + 2*x0*x1 + x1**2", "(x0 + x1)**2", symbols) == 1.0
    assert _score_rational("  x0 + x1  ", "x0 + x1", symbols) == 1.0
    assert _score_rational("-x0/x1", "-x0/x1", symbols) == 1.0
    assert _score_rational("x0 + x1", "x0 - x1", symbols) == 0.0


def test_score_rational_rejects_code_execution_payloads(tmp_path):
    symbols = _symbols()
    gold = "x0 + x1"
    marker = tmp_path / "pwned"

    payloads = [
        f"__import__('os').system('touch {marker}')",
        f"__import__('pathlib').Path('{marker}').touch()",
        "open('/tmp/pwned', 'w').write('x')",
        "exec('import os')",
        "().__class__.__bases__[0].__subclasses__()",
        "x0.__class__",
        "x0.real",
        "lambda: x0",
        "x0; import os",
        "y0 + x1",
        "Rational(1, 2) + x0",
    ]
    for payload in payloads:
        assert _score_rational(payload, gold, symbols) == 0.0, payload
    assert not marker.exists()


def test_cluster_seed_evolution_end_to_end_scoring():
    task = ClusterSeedEvolution()
    entry = task.generate_entry()
    assert task.score_answer(entry.answer, entry) == 1.0
    assert task.score_answer("__import__('os').system('id')", entry) == 0.0
    assert task.score_answer("totally_wrong_answer", entry) == 0.0
