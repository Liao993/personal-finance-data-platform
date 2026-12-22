"""House records: filters, three views of the same rows, and a CSV download."""
from __future__ import annotations

import datetime

import pandas as pd  # type: ignore
import streamlit as st  # type: ignore
from modules.house_expenses.middle_layer.records import (
    TOTAL, category_by_year, filter_rows, month_by_category, prepare,
)
from utils.formatting import money

EVERY, BY_YEAR, BY_MONTH = "Every expense", "Category by year", "Month by category"
SHADE = "background-color: rgba(128,128,128,.12)"
TOTAL_STYLE = "font-weight: 700; background-color: rgba(37,125,224,.25)"
TYPE_TINTS = {
    "Mortgage": "rgba(202,138,4,.30)",
    "Extra Mortgage": "rgba(217,119,6,.45)",
    "Regular Expenses": "rgba(40,145,63,.30)",
    "Repairs": "rgba(124,58,237,.32)",
    "Tax": "rgba(2,132,199,.32)",
}


def _amount(value) -> str:
    return money(value) if value else "–"


def _every_expense(data: pd.DataFrame):
    """Months alternate between plain and shaded, so each month reads as a block."""
    shown = data[["Date", "Item", "Category", "Type", "Amount"]].astype({"Amount": float})
    shaded = data["Month"].ne(data["Month"].shift()).cumsum() % 2 == 0
    return (
        shown.style
        .apply(lambda row: [SHADE if shaded[row.name] else ""] * len(row), axis=1)
        .map(lambda t: f"background-color: {TYPE_TINTS.get(t, 'rgba(128,128,128,.3)')}", subset=["Type"])
        .format({"Date": "{:%Y-%m-%d}", "Amount": money})
    )


def _totals(table: pd.DataFrame):
    label = table.columns[0]
    numbers = list(table.columns[1:])
    shown = table.astype({column: float for column in numbers})
    return (
        shown.style
        .apply(lambda row: [
            TOTAL_STYLE if row[label] == TOTAL else ("font-weight: 700" if column == TOTAL else "")
            for column in shown.columns
        ], axis=1)
        .format(_amount, subset=numbers)
    )


def records_table(rows: pd.DataFrame) -> None:
    st.subheader("House records")
    data = prepare(rows)

    col_year, col_category, col_search = st.columns([2, 3, 3])
    years = col_year.multiselect(
        "Year", sorted(data["Year"].unique(), reverse=True), placeholder="All years", key="house_years")
    categories = col_category.multiselect(
        "Category", sorted(data["Category"].unique()), placeholder="All categories", key="house_categories")
    search = col_search.text_input(
        "Search", placeholder="Item or category, e.g. furnace", key="house_search")
    picked = filter_rows(data, years, categories, search)

    col_view, col_download = st.columns([5, 1], vertical_alignment="bottom")
    view = col_view.segmented_control(
        "View", [EVERY, BY_YEAR, BY_MONTH], default=EVERY, key="house_view",
        label_visibility="collapsed") or EVERY
    if picked.empty:
        st.info("No house expense matches these filters.")
        return

    if view == EVERY:
        table = picked[["Date", "Item", "Category", "Type", "Amount"]].assign(Date=picked["Date"].dt.date)
        styled = _every_expense(picked)
    else:
        table = category_by_year(picked) if view == BY_YEAR else month_by_category(picked)
        styled = _totals(table)

    months = picked["Month"].nunique()
    total = picked["Amount"].sum()
    st.markdown(
        f"**{len(picked)}** expenses, **{money(total)}** in total, "
        f"**{money(total / months)}** per month with an expense".replace("$", r"\$")
    )
    st.dataframe(
        styled, hide_index=True, width="stretch", height=min(38 + 35 * len(table), 600),
    )
    col_download.download_button(
        "Download CSV", table.to_csv(index=False).encode("utf-8-sig"),
        file_name=f"house_{view.lower().replace(' ', '_')}_{datetime.date.today()}.csv",
        mime="text/csv", width="stretch",
    )

    not_from_sheet = picked[~picked["from_sheet"].astype(bool)]
    if not not_from_sheet.empty:
        with st.expander(f"{len(not_from_sheet)} of these rows did not come from the Google Sheet"):
            st.markdown(
                "They were entered another way, so changing the sheet does not change them. "
                "If one is a duplicate of a sheet row, delete it on Admin > Expenses."
            )
            st.dataframe(_every_expense(not_from_sheet.reset_index(drop=True)),
                         hide_index=True, width="stretch")
