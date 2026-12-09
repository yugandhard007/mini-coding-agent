import time


class RateLimiter:
    def __init__(self, limit, window, clock=time.monotonic):
        self.limit = limit
        self.window = window
        self.clock = clock
        self._hits = []

    def allow(self):
        now = self.clock()
        recent = [t for t in self._hits if now - t <= self.window]
        if len(recent) >= self.limit:
            return False
        self._hits.append(now)
        return True
