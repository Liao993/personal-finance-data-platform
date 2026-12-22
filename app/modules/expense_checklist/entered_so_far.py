"""The "Entered so far" box on Expense Input and Upload Expense.

Shows one month's regular spending so far and how many rows and dollars each
card has, read live from the expense table, so a save shows at once.
"""
from __future__ import annotations

from decimal import Decimal

import pandas as pd  # type: ignore
import streamlit as st  # type: ignore

from backend.checklist_backend import (
    ChecklistError,
    fetch_card_totals,
    fetch_regular_spending,
)
from modules.expense_checklist.months import (
    add_months,
    first_of_month,
    local_today,
    money,
)

# Month choices: this month and the 2 before it (statements arrive late).
MONTH_CHOICES = 3


TOTAL_LABEL = "Total"


def card_table(totals: dict, month) -> pd.DataFrame:
    """Rows and $ per card for one month, largest first, from fetch_card_totals(),
    with a Total row at the bottom (empty table when the month has no rows)."""
    rows = [
        (method or "(none)", n_rows, amount)
        for (method, m), (n_rows, amount) in totals.items()
        if m == month
    ]
    rows.sort(key=lambda r: (-r[2], r[0]))
    if rows:
        rows.append((
            TOTAL_LABEL,
            sum(n for _, n, _ in rows),
            sum((amount for _, _, amount in rows), Decimal("0")),
        ))
    return pd.DataFrame(
        [(name, n, money(amount)) for name, n, amount in rows],
        columns=["Payment method", "Rows", "Amount"],
    )


def _bold_total(row: pd.Series) -> list[str]:
    style = "font-weight: bold" if row["Payment method"] == TOTAL_LABEL else ""
    return [style] * len(row)


def entered_so_far(key: str) -> None:
    """Draw the box. `key` keeps the month picker apart on each page."""
    this_month = first_of_month(local_today())
    months = [add_months(this_month, -n) for n in range(MONTH_CHOICES)]
    with st.container(border=True):
        left, right = st.columns([3, 1], vertical_alignment="center")
        left.markdown("**Entered so far**")
        month = right.selectbox(
            "Month",
            months,
            format_func=lambda m: m.strftime("%B %Y"),
            key=f"entered_so_far_month_{key}",
            label_visibility="collapsed",
        )
        try:
            spending = fetch_regular_spending(month)
            totals = fetch_card_totals([month])
        except ChecklistError as error:
            st.caption(f"Could not read the expense table: {error}")
            return
        metric_col, table_col = st.columns([1, 2])
        metric_col.metric("Regular spending so far", money(spending))
        table = card_table(totals, month)
        if table.empty:
            table_col.caption("No statement rows for this month yet.")
        else:
            table_col.dataframe(table.style.apply(_bold_total, axis=1),
                                hide_index=True, width="stretch")
        st.caption(
            "Regular spending leaves out trips and fund-paid rows. "
            "Card rows count every statement row (house rows are on House Expenses), "
            "so **Total** is everything entered on cards this month. "
            "Tick finished statements on **Expense Source Checklist**."
        )
