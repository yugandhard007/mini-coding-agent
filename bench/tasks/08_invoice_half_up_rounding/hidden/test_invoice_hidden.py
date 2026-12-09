from decimal import Decimal
from invoice import invoice_total, line_total


def test_quantity():
    assert line_total(0.125, 3) == Decimal("0.38")


def test_invoice():
    assert invoice_total([(1.005, 1), (2.5, 2)]) == Decimal("6.01")


def test_type():
    assert isinstance(line_total(1, 1), Decimal)
