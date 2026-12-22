"""Shared display formatting for the pages."""
from __future__ import annotations

from decimal import Decimal


def money(value: Decimal | float | int) -> str:
    """Dollars with 2 decimals and the sign in front: -$1,234.50."""
    sign = "-" if value < 0 else ""
    return f"{sign}${abs(value):,.2f}"
