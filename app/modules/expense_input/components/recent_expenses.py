"""Recent expenses on Expense Input: the last 3 months, one table per month,
newest first, to check whether an expense is already entered."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

import pandas as pd  # type: ignore
import streamlit as st  # type: ignore

from backend.expense_backend import fetch_recent_expenses
from modules.expense_checklist.months import (
    add_months,
    cell_summary,
    first_of_month,
    local_today,
)

MONTHS_SHOWN = 3
ALL_MONTHS = f"Last {MONTHS_SHOWN} months"
ALL_CARDS = "All payment methods"
NO_CARD = "(none)"


def months_to_show(rows: pd.DataFrame, today: date) -> list[date]:
    """This month and the 2 before it, plus any later month that has rows
    (an expense dated ahead), newest first."""
    this_month = first_of_month(today)
    months = {add_months(this_month, -n) for n in range(MONTHS_SHOWN)}
    months |= {first_of_month(d) for d in rows["date"]}
    return sorted(months, reverse=True)


def filter_rows(rows: pd.DataFrame, card: str = ALL_CARDS, text: str = "") -> pd.DataFrame:
    """Rows of one payment method whose item, category, note or amount
    contains `text` (any case; "$" and "," in an amount are ignored)."""
    if card != ALL_CARDS:
        rows = rows[rows["payment_method"].fillna(NO_CARD) == card]
    text = text.strip().lower()
    if not text or rows.empty:
        return rows
    found = pd.Series(False, index=rows.index)
    for column in ("items", "category", "source_notes"):
        found |= rows[column].fillna("").str.lower().str.contains(text, regex=False)
    amount = text.replace("$", "").replace(",", "")
    if amount:
        found |= rows["amount"].astype(str).str.contains(amount, regex=False)
    return rows[found]


def _month_table(rows: pd.DataFrame) -> None:
    st.dataframe(
        rows.assign(
            amount=rows["amount"].astype(float),  # display only
            **{c: rows[c].fillna("") for c in
               ("payment_method", "source_notes", "injection_source")},
        ),
        hide_index=True,
        width="stretch",
        column_order=["date", "items", "amount", "category", "payment_method",
                      "exclude_from_monthly", "source_notes", "injection_source"],
        column_config={
            "date": st.column_config.DateColumn("Date", format="ddd, MMM D"),
            "items": "Item",
            "amount": st.column_config.NumberColumn("Amount", format="dollar"),
            "category": "Category",
            "payment_method": "Payment method",
            "exclude_from_monthly": st.column_config.CheckboxColumn("Paid by a fund"),
            "source_notes": "Note",
            "injection_source": "Entered from",
        },
    )


@st.fragment
def recent_expenses() -> None:
    """Draw the list. A fragment, so filtering does not rerun the form above."""
    st.subheader("Recent expenses")
    st.caption("Check here if an expense is already entered. Newest first; "
               "house rows are on House Expenses.")
    today = local_today()
    rows = fetch_recent_expenses(add_months(first_of_month(today), 1 - MONTHS_SHOWN))
    if rows is None:
        st.warning("Could not read the recent expenses.")
        return

    months = months_to_show(rows, today)
    month_col, card_col, text_col = st.columns(3)
    month = month_col.selectbox(
        "Month", [ALL_MONTHS, *months], key="recent_expenses_month",
        format_func=lambda m: m if m == ALL_MONTHS else m.strftime("%B %Y"),
    )
    cards = sorted(rows["payment_method"].fillna(NO_CARD).unique())
    card = card_col.selectbox("Payment method", [ALL_CARDS, *cards],
                              key="recent_expenses_card")
    text = text_col.text_input("Search", key="recent_expenses_search",
                               placeholder="Store, category, note or amount")

    shown = filter_rows(rows, card, text)
    for m in months if month == ALL_MONTHS else [month]:
        in_month = shown[[first_of_month(d) == m for d in shown["date"]]]
        total = sum(in_month["amount"], Decimal("0"))
        st.markdown(f"**{m.strftime('%B %Y')}** · {cell_summary(len(in_month), total)}")
        if not in_month.empty:
            _month_table(in_month)
