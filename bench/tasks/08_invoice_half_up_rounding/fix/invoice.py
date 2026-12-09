from decimal import ROUND_HALF_UP, Decimal


def line_total(price, qty):
    amount = Decimal(str(price)) * Decimal(str(qty))
    return amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def invoice_total(lines):
    return sum((line_total(p, q) for p, q in lines), Decimal("0"))
