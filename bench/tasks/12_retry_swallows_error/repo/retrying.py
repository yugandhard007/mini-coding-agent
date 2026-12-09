def retry(fn, attempts=3, exceptions=(Exception,), on_retry=None):
    for i in range(attempts):
        try:
            return fn()
        except exceptions as exc:
            if on_retry:
                on_retry(i + 1, exc)
    return None
