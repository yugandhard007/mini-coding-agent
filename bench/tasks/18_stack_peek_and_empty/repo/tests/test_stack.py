import pytest
from stack import EmptyStackError, Stack


def test_peek_top():
    s = Stack()
    s.push(1)
    s.push(2)
    assert s.peek() == 2


def test_empty_pop():
    with pytest.raises(EmptyStackError):
        Stack().pop()
