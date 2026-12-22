"""Recent expenses list on Expense Input (no database)."""
from datetime import date
from decimal import Decimal

import pandas as pd

from modules.expense_input.components.recent_expenses import (
    NO_CARD,
    filter_rows,
    months_to_show,
)

ROWS = pd.DataFrame(
    [
        (date(2027, 1, 9), "Corner Shop", Decimal("1234.50"), "Groceries", "Card A", None),
        (date(2026, 12, 2), "Cinema", Decimal("20.00"), "Fun", None, "with Joe"),
        (date(2026, 11, 5), "corner shop", Decimal("8.25"), "Groceries", "Card B", None),
    ],
    columns=["date", "items", "amount", "category", "payment_method", "source_notes"],
)


def test_months_are_the_last_three_newest_first_across_a_year():
    assert months_to_show(ROWS.iloc[:0], date(2027, 1, 15)) == [
        date(2027, 1, 1), date(2026, 12, 1), date(2026, 11, 1),
    ]


def test_an_expense_dated_ahead_still_gets_its_month():
    assert months_to_show(ROWS, date(2026, 12, 31))[0] == date(2027, 1, 1)


def test_filter_by_card_and_text():
    assert len(filter_rows(ROWS)) == 3
    assert filter_rows(ROWS, NO_CARD)["items"].tolist() == ["Cinema"]
    assert len(filter_rows(ROWS, text=" CORNER ")) == 2
    assert filter_rows(ROWS, "Card B", "corner")["amount"].tolist() == [Decimal("8.25")]
    assert filter_rows(ROWS, text="joe")["items"].tolist() == ["Cinema"]
    assert filter_rows(ROWS, text="$1,234.5")["payment_method"].tolist() == ["Card A"]
    assert filter_rows(ROWS, text="(").empty
