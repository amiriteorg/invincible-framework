from decimal import ROUND_HALF_UP, Decimal


def total(prices):
    """Sum decimal price strings and return the total as a string with two decimals."""
    amount = sum((Decimal(p) for p in prices), Decimal("0"))
    return str(amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
