import pytest
from retrying import retry


def test_call_count_and_success():
    calls = []
    def flaky():
        calls.append(1)
        if len(calls) < 3:
            raise ValueError
        return "ok"
    assert retry(flaky, attempts=3) == "ok"
    assert len(calls) == 3


def test_attempt_limit():
    calls = []
    def always():
        calls.append(1)
        raise KeyError("k")
    with pytest.raises(KeyError):
        retry(always, attempts=2)
    assert len(calls) == 2


def test_unlisted_exception_not_retried():
    calls = []
    def bad():
        calls.append(1)
        raise TypeError
    with pytest.raises(TypeError):
        retry(bad, attempts=3, exceptions=(ValueError,))
    assert len(calls) == 1
