from cart import Cart


def test_initial_items_are_kept():
    c = Cart([("pear", 2)])
    c.add("fig", 3)
    assert c.total_qty() == 5


def test_many_carts():
    carts = [Cart() for _ in range(3)]
    carts[0].add("x")
    assert [c.total_qty() for c in carts] == [1, 0, 0]
