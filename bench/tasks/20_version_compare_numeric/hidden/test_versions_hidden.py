from versions import compare, is_newer


def test_padding():
    assert compare("1.2", "1.2.0") == 0


def test_order():
    assert compare("2.0", "10.0") == -1
    assert not is_newer("1.0.0", "1.0.0")
    assert compare("0.0.10", "0.0.9") == 1
