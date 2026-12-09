from shop.checkout import checkout_total
from shop.discounts import apply_discount
from shop.coupons import coupon_rate


def test_contract_unchanged():
    assert apply_discount(100, 10) == 90
    assert coupon_rate("vip25") == 0.25


def test_vip_and_unknown():
    assert checkout_total(80.0, "vip25") == 60.0
    assert checkout_total(80.0, "NOPE") == 80.0
    assert checkout_total(80.0) == 80.0
