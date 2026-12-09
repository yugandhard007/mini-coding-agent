from .coupons import coupon_rate
from .discounts import apply_discount


def checkout_total(subtotal, coupon=None):
    if coupon:
        return apply_discount(subtotal, coupon_rate(coupon))
    return round(subtotal, 2)
