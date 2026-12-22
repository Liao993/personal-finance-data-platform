"""Month helpers and cell text for the Expense Source Checklist (no database)."""
from __future__ import annotations

import os
from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from utils.formatting import money  # noqa: F401  (pages import it from here)

APP_TIMEZONE = ZoneInfo(os.environ.get("APP_TIMEZONE") or "America/Toronto")

# Columns shown: 2 months before the chosen month, the month, 1 month after.
MONTHS_BEFORE = 2
MONTHS_AFTER = 1


def local_today() -> date:
    return datetime.now(APP_TIMEZONE).date()


def add_months(month: date, count: int) -> date:
    """First day of the month `count` months after `month` (negative = before)."""
    index = month.year * 12 + (month.month - 1) + count
    return date(index // 12, index % 12 + 1, 1)


def first_of_month(value: date) -> date:
    return date(value.year, value.month, 1)


def months_around(anchor: date) -> list[date]:
    """[2 months before, 1 before, anchor month, 1 after], first days, oldest first."""
    start = first_of_month(anchor)
    return [add_months(start, n) for n in range(-MONTHS_BEFORE, MONTHS_AFTER + 1)]


def month_label(month: date) -> str:
    """'Dec 2026'."""
    return month.strftime("%b %Y")


def cell_summary(n_rows: int, amount: Decimal) -> str:
    """What one card has in one month: '5 rows · $320.10', or 'No rows'."""
    if not n_rows:
        return "No rows"
    word = "row" if n_rows == 1 else "rows"
    return f"{n_rows} {word} · {money(amount)}"


def split_status(month: date, split_months: set[date]) -> str:
    return "Done" if month in split_months else "Not done"
