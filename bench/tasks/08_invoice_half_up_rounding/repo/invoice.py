from decimal import Decimal


def line_total(price, qty):
    return Decimal(str(round(price * qty, 2)))


def invoice_total(lines):
    return sum((line_total(p, q) for p, q in lines), Decimal("0"))
