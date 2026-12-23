import pytest

from reasoning_core.tasks.function_manipulation import FunctionManipulation
from reasoning_core.template import Entry


@pytest.mark.parametrize("answer, gold, score", [
    ("3x - 3", "3*x - 3", 1),
    (r"\(-\frac{2}{3}x - 1\)", "-2/3*x - 1", 1),
    (r"$\frac{1}{2}x^{2}+x+\frac{1}{2}$", "1/2*x^2 + x + 1/2", 1),
    (r"\frac{x^{2}+1}{2}+x", "1/2*x^2 + x + 1/2", 1),
    ("(x^2)/2 + x + 1/2", "1/2*x^2 + x + 1/2", 1),
    (r"\frac{x^{ 2 }+1}{2}+x", "1/2*x^2 + x + 1/2", 1),
    (r"\frac{x^{1}2}{2}", "1/2*x^12", 0),
    ("3x - 2", "3*x - 3", 0),
    ("x3 - 3", "3*x - 3", 0),
    ("", "3*x - 3", 0),
])
def test_polynomial_notation(answer, gold, score):
    entry = Entry(metadata={"mode": "polynomial"}, answer=gold)
    assert FunctionManipulation().score_answer(answer, entry) == score


@pytest.mark.parametrize("answer, score", [("-3/2", 1), (r"-\frac{3}{2}", 1), ("3/2", 0), ("-3", 0)])
def test_rational_notation(answer, score):
    entry = Entry(metadata={"mode": "value"}, answer="-3/2")
    assert FunctionManipulation().score_answer(answer, entry) == score
