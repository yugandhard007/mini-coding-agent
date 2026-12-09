import pytest
from stack import EmptyStackError, Stack


def test_empty_peek():
    with pytest.raises(EmptyStackError):
        Stack().peek()


def test_lifo():
    s = Stack()
    for i in range(3):
        s.push(i)
    assert [s.pop() for _ in range(3)] == [2, 1, 0]
    assert len(s) == 0
