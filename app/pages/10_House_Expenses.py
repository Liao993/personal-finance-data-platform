import pandas as pd  # type: ignore
import streamlit as st  # type: ignore

from backend.expense_backend import fetch_house_expesne
from backend.transaction_backend import fetch_all_transaction_data
from modules.house_expenses.components.charts import spending_by_year
from modules.house_expenses.components.kpi import annual_kpi
from modules.house_expenses.components.records_table import records_table
from modules.house_expenses.components.sheet_sync import sheet_sync

st.set_page_config(page_title="House Expenses", page_icon="💰", layout="wide")


def house_expenses():
    col_title, col_btn = st.columns([3, 1], vertical_alignment="bottom")
    col_title.title("House Expenses")
    clicked = col_btn.button(
        "🔄 Fetch House Information", type="primary", width="stretch",
        help="Makes the app match your Google Sheet: new rows are added, edited rows are "
             "updated and deleted rows are removed. The sheet itself is never changed.",
    )
    sheet_sync(clicked)

    rows = fetch_house_expesne()
    if rows.empty:
        st.info("No house expenses yet. Fetch them from your Google Sheet with the button above.")
        return
    newest = pd.to_datetime(rows["date"]).max()
    st.caption(f"{len(rows)} house expenses, the newest from {newest:%Y-%m-%d}. The Google Sheet is the source.")

    _, transactions = fetch_all_transaction_data()
    annual_kpi(rows, transactions)
    spending_by_year(rows)
    records_table(rows)


if __name__ == "__main__":
    house_expenses()
