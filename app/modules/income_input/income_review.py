import streamlit as st # type: ignore
import pandas as pd # type: ignore
from utils.reference_data import get_default_spending_account

def review_income_input(review_data_key):
    reviewed_data = st.session_state.get(review_data_key, {})
    st.subheader("Your Earning Input Information:")

    income_date         = reviewed_data.get('date', '')
    income_amount       = f"${reviewed_data.get('amount', 0.00):,.2f}"
    income_source       = reviewed_data.get('source', '')
    payer = reviewed_data.get('payer') or '(not set)'
    if reviewed_data.get('payer_is_new'):
        payer += " (new, added to the payer list)"
    income_regular      = 'Yes' if reviewed_data.get('regular', False) else 'No'
    income_notes        = reviewed_data.get('notes', '')
    deposit_account     = reviewed_data.get('deposit_account', get_default_spending_account())
    exclude_from_monthly = 'Yes' if reviewed_data.get('exclude_from_monthly', False) else 'No'
    fund_category = reviewed_data.get('fund_category') or ''

    data = {
        "Date":            [income_date],
        "Amount":          [income_amount],
        "Payer":           [payer],
        "Source":          [income_source],
        "Regular":         [income_regular],
        "Notes":           [income_notes],
        "Deposit Account": [deposit_account],
        "Exclude from Monthly Calculation": [exclude_from_monthly],
        "Fund Category": [fund_category],
    }

    df = pd.DataFrame(data)
    st.dataframe(df)

    return reviewed_data
