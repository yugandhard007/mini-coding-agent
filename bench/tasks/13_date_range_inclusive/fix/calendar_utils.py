from datetime import date, timedelta


def date_range(start: date, end: date):
    """All dates from start to end, inclusive of both."""
    days = (end - start).days
    return [start + timedelta(days=i) for i in range(days + 1)]
