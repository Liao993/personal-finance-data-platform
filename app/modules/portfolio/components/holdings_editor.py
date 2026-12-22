"""⚙️ Manage Holdings: every holding in one editable table.

Add a row at the bottom, delete with the row's checkbox + 🗑, change any cell.
💾 Save checks every row first (account, fund and asset class must be in their
Admin lists, units > 0 ...): if any row is wrong nothing is saved.
"""
import pandas as pd  # type: ignore
import psycopg2  # type: ignore
import streamlit as st  # type: ignore

from backend.portfolio_backend import (
    HOLDING_FIELDS, apply_holding_changes, duplicate_lots, fetch_all_holdings,
    find_holding_changes, merge_lots,
)
from models.portfolio_models import ASSET_TYPES
from modules.settings.list_editor import run_in_transaction
from utils.reference_data import get_accounts, get_asset_classes, get_fund_categories

FLASH_KEY = "portfolio_holdings_flash"
EDITOR_KEY = "portfolio_holdings_editor"


def _frame(df: pd.DataFrame) -> pd.DataFrame:
    columns = ["id", *HOLDING_FIELDS, "current_price", "market_value_cad", "gain_cad"]
    if df.empty:
        return pd.DataFrame(columns=columns)
    frame = df[columns].reset_index(drop=True)
    frame["notes"] = frame["notes"].fillna("")
    return frame


SORT_COLUMNS = {
    "Ticker": "ticker", "Type": "asset_type", "Account": "account_name",
    "Fund": "fund_category", "Asset class": "asset_class", "Units / amount": "units",
    "Currency": "currency", "Avg book price": "avg_book_price",
    "Value (CAD)": "market_value_cad", "Gain / loss (CAD)": "gain_cad",
}


def _sorted(frame: pd.DataFrame) -> tuple[pd.DataFrame, str]:
    """Sort the table by the column picked above it (empty values last).
    Returns the frame and an id of the sort (part of the table's key, so a new
    sort starts from the saved rows: unsaved edits are dropped)."""
    cols = st.columns([3, 2])
    label = cols[0].selectbox("Sort by", list(SORT_COLUMNS), key="portfolio_holdings_sort")
    order = cols[1].radio("Order", ["A → Z / small → big", "Z → A / big → small"],
                          horizontal=True, key="portfolio_holdings_sort_order")
    column = SORT_COLUMNS[label]
    sort_id = f"{column}_{order[0]}"
    if frame.empty:
        return frame, sort_id
    keys = frame[column].map(lambda v: v.lower() if isinstance(v, str) else v)
    position = keys.sort_values(ascending=order.startswith("A"), na_position="last",
                                kind="stable").index
    return frame.loc[position].reset_index(drop=True), sort_id


def _column_config(df: pd.DataFrame) -> dict:
    def options(names, column):
        used = [v for v in df.get(column, pd.Series(dtype=object)).dropna().unique()
                if v not in names]
        return [*names, *used]

    return {
        "id": None,  # hidden
        "ticker": st.column_config.TextColumn(
            "Ticker", required=True,
            help="Exchange symbol (XEQT.TO, VOO). For Cash any label, e.g. CASH."),
        "asset_type": st.column_config.SelectboxColumn(
            "Type", options=list(ASSET_TYPES), required=True,
            help="Cash = HISA / Notice / uninvested cash: Units is the amount."),
        "account_name": st.column_config.SelectboxColumn(
            "Account", options=options(get_accounts(), "account_name"), required=True),
        "fund_category": st.column_config.SelectboxColumn(
            "Fund", options=options(get_fund_categories(), "fund_category"),
            help="Empty = (No fund)."),
        "asset_class": st.column_config.SelectboxColumn(
            "Asset class", options=options(get_asset_classes(), "asset_class"),
            help="Empty = (Not set). The list is on 🎯 Investment Strategy > Asset classes."),
        "units": st.column_config.NumberColumn(
            "Units / amount", min_value=0.0001, format="%.4f", required=True),
        "currency": st.column_config.SelectboxColumn(
            "Currency", options=["CAD", "USD"], required=True, default="CAD"),
        "avg_book_price": st.column_config.NumberColumn(
            "Avg book price", min_value=0.0001, format="%.4f",
            help="Average book price per unit from your broker app, in the holding's "
                 "currency. Leave empty if unknown. Not used for Cash."),
        "gain_cad": st.column_config.NumberColumn(
            "Gain / loss (CAD)", format="dollar", disabled=True,
            help="Market value − avg book price × units (no dividends)."),
        "notes": st.column_config.TextColumn("Notes"),
        "current_price": st.column_config.NumberColumn(
            "Price", format="%.4f", disabled=True),
        "market_value_cad": st.column_config.NumberColumn(
            "Value (CAD)", format="dollar", disabled=True),
    }


def _reset_editor() -> None:
    """Forget unsaved table edits (every sort's table)."""
    for key in [k for k in st.session_state if str(k).startswith(EDITOR_KEY)]:
        del st.session_state[key]


def _merge_section(df: pd.DataFrame) -> None:
    groups = duplicate_lots(df)
    if not groups:
        return
    by_id = df.set_index("id")
    lines = [
        f"- {by_id.at[ids[0], 'ticker']} in {by_id.at[ids[0], 'account_name']} "
        f"({by_id.at[ids[0], 'fund_category'] or 'no fund'}): {len(ids)} rows"
        for ids in groups
    ]
    st.warning("Same holding on more than one row (same ticker, type, account, fund, "
               "asset class and currency):\n" + "\n".join(lines))
    if st.button("🔗 Merge them into one row each (units added up)",
                 key="portfolio_merge_lots"):
        try:
            merged = run_in_transaction(lambda cursor: merge_lots(cursor, groups))
        except (RuntimeError, psycopg2.Error) as error:
            st.error(f"Nothing was merged: {error}")
            return
        st.session_state[FLASH_KEY] = f"Merged {merged} duplicate row(s)."
        _reset_editor()
        st.rerun()


def holdings_editor() -> None:
    st.subheader("⚙️ Manage holdings")
    st.markdown(
        "- **Bought something new**: type it in the empty row at the bottom.\n"
        "- **Bought more / sold some**: change **Units** (and **Avg book price** "
        "from your broker app).\n"
        "- **Sold all of it**: delete the row (tick its left box, then 🗑). The cash "
        "stays in the account and isn't tracked here.\n"
        "- **Price, value and gain / loss** fill in by themselves "
        "(🔄 Fetch Live Prices).\n"
        "- **Chequing cash** is not typed here: each investment fund's balance in "
        "accounts ticked **Cash on Portfolio** (Admin > Accounts) is added to the "
        "📊 Dashboard by itself, live from Current Saving.\n"
        "- **💾 Save** checks every row first: if one is wrong, nothing is saved. "
        "Save before you change the sort, or the new sort drops your edits."
    )
    if FLASH_KEY in st.session_state:
        st.success(st.session_state.pop(FLASH_KEY))

    df = fetch_all_holdings()
    _merge_section(df)
    original, sort_id = _sorted(_frame(df))

    edited = st.data_editor(
        original,
        column_config=_column_config(df),
        column_order=["ticker", "asset_type", "account_name", "fund_category",
                      "asset_class", "units", "currency", "avg_book_price",
                      "current_price", "market_value_cad", "gain_cad", "notes"],
        num_rows="dynamic",
        hide_index=True,
        use_container_width=True,
        key=f"{EDITOR_KEY}_{sort_id}",
    )

    no_class = edited["asset_class"].isna().sum() if not edited.empty else 0
    no_fund = edited["fund_category"].isna().sum() if not edited.empty else 0
    if no_class or no_fund:
        st.info(f"{no_class} row(s) without asset class, {no_fund} without fund: "
                   "they show as (Not set) / (No fund) on the dashboard.")

    if st.button("💾 Save holdings", key="portfolio_save_holdings"):
        inserts, updates, deletes, errors = find_holding_changes(
            original.to_dict("records"), edited.to_dict("records"))
        if errors:
            st.error("Nothing was saved. Fix these rows:\n\n- " + "\n- ".join(errors))
            return
        if not (inserts or updates or deletes):
            st.info("No changes to save.")
            return
        try:
            run_in_transaction(
                lambda cursor: apply_holding_changes(cursor, inserts, updates, deletes))
        except (RuntimeError, psycopg2.Error) as error:
            st.error(f"Nothing was saved: {error}")
            return
        st.session_state[FLASH_KEY] = (
            f"Saved: {len(inserts)} added, {len(updates)} changed, {len(deletes)} deleted.")
        _reset_editor()
        st.rerun()
