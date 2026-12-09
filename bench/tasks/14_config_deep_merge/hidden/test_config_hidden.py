import copy
from config import merge


def test_inputs_untouched():
    a = {"x": {"y": 1}}
    b = {"x": {"z": 2}}
    a0, b0 = copy.deepcopy(a), copy.deepcopy(b)
    merge(a, b)
    assert a == a0 and b == b0


def test_scalar_replaces_dict():
    assert merge({"x": {"y": 1}}, {"x": 3}) == {"x": 3}


def test_deep():
    assert merge({"a": {"b": {"c": 1, "d": 2}}}, {"a": {"b": {"d": 3}}}) == {"a": {"b": {"c": 1, "d": 3}}}
