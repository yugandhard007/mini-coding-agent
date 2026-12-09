from ratelimit import RateLimiter


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def test_old_hits_are_pruned():
    clock = Clock()
    rl = RateLimiter(1, 1, clock)
    for i in range(1000):
        clock.t = float(i)
        assert rl.allow()
    assert len(rl._hits) <= 1


def test_still_limited_inside_window():
    clock = Clock()
    rl = RateLimiter(1, 10, clock)
    assert rl.allow()
    clock.t = 9.99
    assert not rl.allow()
