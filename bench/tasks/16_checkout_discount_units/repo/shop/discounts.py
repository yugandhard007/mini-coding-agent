def apply_discount(price, percent):
    """Reduce price by `percent`, given on a 0-100 scale."""
    if not 0 <= percent <= 100:
        raise ValueError("percent must be between 0 and 100")
    return round(price * (1 - percent / 100), 2)
