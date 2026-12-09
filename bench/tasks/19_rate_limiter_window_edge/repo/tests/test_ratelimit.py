from ratelimit import RateLimiter


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def test_window_expires_exactly():
    clock = Clock()
    rl = RateLimiter(2, 60, clock)
    assert rl.allow() and rl.allow()
    assert not rl.allow()
    clock.t = 60.0
    assert rl.allow()
