def retry(fn, attempts=3, exceptions=(Exception,), on_retry=None):
    if attempts < 1:
        raise ValueError("attempts must be >= 1")
    for i in range(attempts):
        try:
            return fn()
        except exceptions as exc:
            if i == attempts - 1:
                raise
            if on_retry:
                on_retry(i + 1, exc)
