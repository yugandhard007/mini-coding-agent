import pytest
from retrying import retry


def test_reraises():
    def boom():
        raise RuntimeError("down")
    with pytest.raises(RuntimeError):
        retry(boom, attempts=3)
