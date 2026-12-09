COUPONS = {
    "WELCOME10": 0.10,   # fraction of the order
    "VIP25": 0.25,
}


def coupon_rate(code):
    return COUPONS.get(code.upper(), 0.0)
