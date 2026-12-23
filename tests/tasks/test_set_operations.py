import pytest

from reasoning_core.tasks.set_operations import SetExpression, SetMissingElement
from reasoning_core.template import Entry


@pytest.mark.parametrize("task", [SetExpression, SetMissingElement])
def test_empty_set_notations(task):
    entry = Entry(metadata={}, answer="{}")
    assert [task().score_answer(x, entry) for x in ("{}", "∅", "set()", "{1}", "")] == [1, 1, 1, 0, 0]
