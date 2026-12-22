"""Home: where the money came from, where it went, and how the app works.

The parts live in modules/home/ (views, help sections, text and diagrams).
"""
import streamlit as st  # type: ignore

from backend.cash_flow_backend import fetch_cash_flow
from modules.home.cash_flow_view import cash_flow_view
from modules.home.guide import pages_section, routine_section, rules_section
from modules.home.period import period_picker
from modules.home.transfer_view import transfer_view
from utils.funds import get_funds


def main():
    st.set_page_config(page_title="Home", page_icon="💸", layout="wide")
    st.title("Personal Finance Management")
    st.caption("Where the money came from, where it went, and what each fund kept.")

    start, end, label, view = period_picker()
    result = fetch_cash_flow(start, end)
    if result is None:
        st.warning("Could not read the database.")
    else:
        totals, fund_moves, account_moves = result
        if view == "Cash flow":
            cash_flow_view(totals, label)
        elif view == "Fund transfers":
            transfer_view(
                fund_moves, label, "fund transfers",
                "Saved money moved from one fund (left) to another (right). Green: "
                "not spending, the money is still saved. Red: moved into "
                f"{get_funds().house} (a house cost paid from savings) or "
                f"{get_funds().loans} (money lent), which is spending and counts in "
                "\"Spent from funds\" on the Cash flow view.",
                spent_into=get_funds().spent_into,
            )
        else:
            transfer_view(
                account_moves, label, "account transfers",
                "Real moves between bank accounts (Transfer Out → Transfer In). "
                "Fund balances don't change; TFSA / RRSP room counts these.",
            )

    st.divider()
    routine_section()
    st.divider()
    rules_section()
    st.divider()
    pages_section()


if __name__ == "__main__":
    main()
