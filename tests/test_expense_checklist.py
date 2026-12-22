"""Expense Source Checklist helpers (no database)."""
from datetime import date
from decimal import Decimal

from modules.expense_checklist.entered_so_far import card_table
from modules.expense_checklist.months import (
    add_months,
    cell_summary,
    month_label,
    months_around,
    split_status,
)


def test_months_around_crosses_year_end():
    assert months_around(date(2026, 12, 7)) == [
        date(2026, 10, 1), date(2026, 11, 1), date(2026, 12, 1), date(2027, 1, 1),
    ]
    assert months_around(date(2027, 1, 31))[0] == date(2026, 11, 1)


def test_add_months_both_directions():
    assert add_months(date(2026, 1, 1), -1) == date(2025, 12, 1)
    assert add_months(date(2026, 11, 1), 14) == date(2028, 1, 1)


def test_cell_summary_and_labels():
    assert cell_summary(0, Decimal("0")) == "No rows"
    assert cell_summary(1, Decimal("5.95")) == "1 row · $5.95"
    assert cell_summary(12, Decimal("1234.5")) == "12 rows · $1,234.50"
    assert month_label(date(2026, 12, 1)) == "Dec 2026"


def test_split_status_is_automatic():
    split = {date(2026, 10, 1)}
    assert split_status(date(2026, 10, 1), split) == "Done"
    assert split_status(date(2026, 11, 1), split) == "Not done"


def test_card_table_keeps_one_month_largest_first():
    month = date(2026, 12, 1)
    totals = {
        ("Card A", month): (2, Decimal("40.00")),
        ("Cash", month): (1, Decimal("95.10")),
        ("Card B", date(2026, 11, 1)): (3, Decimal("500.00")),
        (None, month): (1, Decimal("1.00")),
    }
    table = card_table(totals, month)
    assert table["Payment method"].tolist() == ["Cash", "Card A", "(none)", "Total"]
    assert table["Amount"].tolist() == ["$95.10", "$40.00", "$1.00", "$136.10"]
    assert table["Rows"].tolist() == [1, 2, 1, 4]


def test_card_table_empty_month_has_no_total_row():
    assert card_table({}, date(2026, 12, 1)).empty
