import math
from units import c_to_f, f_to_c


def test_roundtrip():
    for c in (-40, 0, 37, 100):
        assert math.isclose(f_to_c(c_to_f(c)), c)


def test_freezing():
    assert c_to_f(0) == 32
