from decimal import Decimal, ROUND_HALF_UP


CENT = Decimal("0.01")
MINIMUM_FEE = Decimal("2.00")
FEE_RATE = Decimal("0.03")

def calculate_fee(amount: Decimal) -> Decimal:
    """Return 3% of amount, rounded to cents, with a USD 2.00 minimum."""
    fee = (amount * FEE_RATE).quantize(CENT, rounding=ROUND_HALF_UP)
    return max(fee, MINIMUM_FEE)