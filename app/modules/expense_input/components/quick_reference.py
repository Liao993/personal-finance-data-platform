"""Quick reference for Expense Input and Upload Expense: how to record each
kind of money move, from MONEY_RULES.md section 2. One table for both pages,
so they never disagree."""
from __future__ import annotations

import pandas as pd  # type: ignore
import streamlit as st  # type: ignore

# (what happened, where to record it, what to do). Short, one idea per cell.
RULES: list[tuple[str, str, str]] = [
    ("Everyday expense", "This page",
     "No fund tick. Counts in this month's budget."),
    ("A fund pays (car repair, trip, big one-off)", "This page",
     "Tick Fund Withdrawal Required, pick the fund."),
    ("Spent more than I earned this month", "This page, then Monthly Saving",
     "Enter expenses as normal (no fund tick). Saving the month takes the gap "
     "from Emergency on its own. Emergency isn't in the fund list here."),
    ("Prepaid for a friend", "This page",
     "Real category, tick fund withdrawal, pick Loans out."),
    ("  ↳ friend pays you back", "Transactions > Deposit / Withdrawal",
     "Deposit into Loans out."),
    ("  ↳ never pays back", "Admin > Expenses",
     "Untick the fund withdrawal (it becomes your spending). Don't delete."),
    ("Lend cash from savings", "Transactions > Fund Transfer",
     "Medium-term → Loans out. Repaid: transfer back."),
    ("Money that isn't yours (damage deposit, loan to you)",
     "Transactions > Deposit / Withdrawal",
     "Deposit when it comes in, Withdrawal when you give it back."),
    ("Reward points used at the till", "This page", "Enter only the cash you paid."),
    ("Welcome points bonus", "This page + Earning Input",
     "Full price here + \"Points rewards\" income."),
    ("Refund coming later", "Admin > Expenses",
     "Save as normal now; change or delete the row when the refund arrives."),
    ("House costs", "House Expenses > Sync", "Not here: they come from the Google Sheet."),
]

COLUMNS = ["What happened", "Where", "What to do"]

CSS = """
<style>
[class*="st-key-quick_reference"] td, [class*="st-key-quick_reference"] th {
    font-size: 1.0rem; }
</style>
"""


def rules_frame(extra: list[tuple[str, str, str]] | None = None) -> pd.DataFrame:
    """The table: one row per case, page-specific rows last."""
    return pd.DataFrame([*RULES, *(extra or [])], columns=COLUMNS)


def quick_reference(key: str, extra: list[tuple[str, str, str]] | None = None) -> None:
    """Draw the table in an expander. `key` keeps it apart on each page."""
    st.markdown(CSS, unsafe_allow_html=True)
    with st.container(key=f"quick_reference_{key}"):
        with st.expander("📋 How to record it: quick reference", expanded=False):
            st.table(rules_frame(extra).set_index("What happened"))
