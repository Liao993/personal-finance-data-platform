import streamlit as st  # type: ignore
import pandas as pd  # type: ignore
from modules.current_saving.component.Pivot_Table import Pivot_Table
from utils.marts import read_mart

st.set_page_config(page_title="Current_Status", page_icon="💰", layout="wide")


def fetch_balances() -> pd.DataFrame | None:
    """Every fund's balance per account (dbt mart_current_saving_balances)."""
    return read_mart("""
        SELECT fund AS fund_category, account_name, balance AS amount
        FROM {schema}.mart_current_saving_balances
    """)


def current_saving_status():
    today_date = pd.Timestamp.now().strftime("%Y-%m-%d")
    st.markdown(
        f"<h1 style='color: #ffffff; text-align: center;'>"
        f"Fund Distribution by Account and Category - {today_date}"
        f"</h1>",
        unsafe_allow_html=True,
    )

    balances = fetch_balances()
    if balances is None:
        return

    # House and Loans out are listed below the savings total, with a note
    # (Pivot_Table); they are not savings (MONEY_RULES.md).
    Pivot_Table(balances)

    with st.container(key="current_saving_notes_after"):
        st.markdown(
            "How each fund grew or shrank per year (deposits, withdrawals, net change) "
            "is on **Historical Stats**, under **\"Your funds\"**."
        )

    

if __name__ == "__main__":
    current_saving_status()
