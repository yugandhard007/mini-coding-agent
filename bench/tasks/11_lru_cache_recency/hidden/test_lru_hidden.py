from lru import LRUCache


def test_put_refreshes():
    c = LRUCache(2)
    c.put("a", 1)
    c.put("b", 2)
    c.put("a", 10)
    c.put("c", 3)
    assert c.get("a") == 10 and c.get("b") is None and len(c) == 2


def test_missing_get_does_not_insert():
    c = LRUCache(1)
    assert c.get("x", 5) == 5
    assert len(c) == 0
