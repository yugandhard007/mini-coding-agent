from shop.checkout import checkout_total


def test_welcome_coupon():
    assert checkout_total(200.00, "WELCOME10") == 180.00
