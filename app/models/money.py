"""Money in the input models: Decimal rounded to cents, never float.

Pydantic turns a float from a form into Decimal through its text (12.3 ->
Decimal("12.3")), and to_cents() rounds it to the 2 decimals the NUMERIC(10, 2)
columns store, half up, so 0.1 + 0.2 is saved as 0.30.
"""
from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")


def to_cents(value) -> Decimal:
    return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)


def plain_number(value):
    """numpy / pandas numbers (np.int64 from a data editor) as plain Python
    numbers, which pydantic's Decimal accepts."""
    return value.item() if hasattr(value, "item") else value
