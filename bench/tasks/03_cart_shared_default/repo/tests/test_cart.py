from cart import Cart


def test_carts_are_independent():
    a, b = Cart(), Cart()
    a.add("apple")
    assert b.items == []
