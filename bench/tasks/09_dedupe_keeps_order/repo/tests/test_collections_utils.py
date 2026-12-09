from collections_utils import dedupe


def test_order():
    assert dedupe(["b", "a", "b", "c"]) == ["b", "a", "c"]
