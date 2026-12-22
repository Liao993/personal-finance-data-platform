import streamlit as st  # type: ignore
from datetime import date

from backend.transaction_backend import fetch_last_saved_month


def financial_goals_form() -> dict:
    """Month and house deposit. The split itself comes from each fund's % in
    Admin, shown in the table below the form."""
    saved = st.session_state.get("financial_goals_data", {})

    last = fetch_last_saved_month()
    st.caption(f"Last saved month: **{last}**" if last else "No month is saved yet.")

    with st.form("financial_goals"):
        col1, col2 = st.columns(2)
        with col1:
            goal_date = st.date_input(
                "Date (Please select the last day of the month you want to note)",
                value=saved.get("goal_date", date.today()),
            )
        with col2:
            home_deposit = st.number_input(
                "Home Deposit this month",
                value=float(saved.get("home_deposit", 0.00)),
                format="%.2f",
                help="Money moved into the house fund this month. It is taken off "
                     "before the split and never gets a %.",
            )
        if st.form_submit_button("Calculate"):
            st.session_state["financial_goals_data"] = {
                "goal_date": goal_date,
                "home_deposit": home_deposit,
            }

    return st.session_state.get("financial_goals_data", {})
