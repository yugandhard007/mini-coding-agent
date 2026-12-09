from config import merge


def test_nested():
    d = {"db": {"host": "localhost", "port": 5432}, "debug": False}
    out = merge(d, {"db": {"port": 5433}})
    assert out == {"db": {"host": "localhost", "port": 5433}, "debug": False}
