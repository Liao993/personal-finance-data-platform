import streamlit as st  # type: ignore

from utils.reference_data import get_default_spending_account


def monthly_saving_accounts():
    """The account every Monthly Saving deposit is written to, house deposit
    included (2026-12-13: one account for everything, no separate house
    deposit account). Returns None (and shows why) when it is not marked."""
    spending = get_default_spending_account()
    if not spending:
        st.error("Monthly saving cannot be saved yet: mark the default spending "
                 "account (accounts.is_default_spending).")
        return None
    return spending
