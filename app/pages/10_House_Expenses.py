import pandas as pd  # type: ignore
import streamlit as st  # type: ignore

from backend.expense_backend import fetch_house_expesne
from backend.transaction_backend import fetch_all_transaction_data
from modules.house_expenses.components.charts import (
    spending_by_category, spending_by_type, year_totals, yearly_bars,
)
from modules.house_expenses.components.kpi import annual_kpi
from modules.house_expenses.components.records_table import records_table
from modules.house_expenses.components.sheet_sync import sheet_sync

st.set_page_config(page_title="House Expenses", page_icon="💰", layout="wide")


def charts(rows):
    rows = rows.assign(year=rows["year"].astype(int))
    totals = year_totals(rows)
    st.subheader("Spending by year")
    st.caption("% = share of that year's spending, Extra Mortgage left out.")
    col_type, col_category = st.columns(2)
    with col_type:
        st.markdown("**By type**")
        st.plotly_chart(yearly_bars(spending_by_type(rows), totals), width="stretch", key="house_by_type")
    with col_category:
        st.markdown("**By category**")
        st.plotly_chart(yearly_bars(spending_by_category(rows), totals), width="stretch", key="house_by_category")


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
    charts(rows)
    records_table(rows)


if __name__ == "__main__":
    house_expenses()
