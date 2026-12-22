"""Admin page, Mortgage & income tab: personal figures used by the income
forms and the House Expenses page."""
from __future__ import annotations


import pandas as pd  # type: ignore
import psycopg2  # type: ignore
import streamlit as st  # type: ignore

from backend import money_settings_backend as mb
from modules.settings.list_editor import run_in_transaction
from utils.reference_data import clear_reference_cache

FLASH = "settings_flash_money"


def _settings_form(current: dict) -> None:
    with st.form("settings_money_form"):
        st.markdown("**Income and mortgage**")
        c1, c2, c3 = st.columns(3)
        income = c1.number_input(
            "Biweekly income", min_value=0.0, step=50.0, format="%.2f",
            value=float(current["biweekly_income"]),
            help="Default amount in the income forms.",
        )
        total = c2.number_input(
            "Mortgage total", min_value=0.0, step=1000.0, format="%.2f",
            value=float(current["mortgage_total"]), help="The original loan.",
        )
        left = c3.number_input(
            "Mortgage left", min_value=0.0, step=100.0, format="%.2f",
            value=float(current["mortgage_left"]),
            help="Balance still owed. Update it from your mortgage statement.",
        )
        submitted = st.form_submit_button("💾 Save income and mortgage")
    if not submitted:
        return
    st.session_state.pop(FLASH, None)
    try:
        cleaned = mb.clean_settings({
            "biweekly_income": income, "mortgage_total": total,
            "mortgage_left": left,
        })
    except ValueError as error:
        st.error(str(error))
        return
    changes = mb.changed_settings(current, cleaned)
    if not changes:
        st.info("No changes to save.")
        return
    try:
        run_in_transaction(lambda cursor: mb.save_settings(cursor, changes))
    except (RuntimeError, psycopg2.Error) as error:
        st.error(f"Nothing was saved: {error}")
        return
    clear_reference_cache()
    st.session_state[FLASH] = f"Saved {len(changes)} change(s)."
    st.rerun()


def _mortgage_years(rows: list[dict]) -> None:
    st.markdown("**Mortgage paid per year**")
    st.caption(
        "Principal and interest paid in each finished year, from your yearly "
        "mortgage statement. Add a row for a new year at the bottom of the table. "
        "Years can't be removed: set them to 0 instead."
    )
    frame = pd.DataFrame(
        [{"year": r["year"], "principal": float(r["principal"]),
          "interest": float(r["interest"])} for r in rows],
        columns=["year", "principal", "interest"],
    )
    edited = st.data_editor(
        frame,
        column_config={
            "year": st.column_config.NumberColumn(
                "Year", min_value=mb.MIN_YEAR, max_value=mb.MAX_YEAR, step=1, format="%d"),
            "principal": st.column_config.NumberColumn("Principal", min_value=0, format="%.2f"),
            "interest": st.column_config.NumberColumn("Interest", min_value=0, format="%.2f"),
        },
        hide_index=True,
        num_rows="dynamic",
        use_container_width=True,
        key="settings_mortgage_years",
    )
    if not st.button("💾 Save mortgage years", key="settings_save_mortgage_years"):
        return
    st.session_state.pop(FLASH, None)
    try:
        upserts = mb.clean_mortgage_years(rows, edited.to_dict("records"))
    except ValueError as error:
        st.error(str(error))
        return
    if not upserts:
        st.info("No changes to save.")
        return
    try:
        run_in_transaction(lambda cursor: mb.save_mortgage_years(cursor, upserts))
    except (RuntimeError, psycopg2.Error) as error:
        st.error(f"Nothing was saved: {error}")
        return
    clear_reference_cache()
    st.session_state[FLASH] = f"Saved {len(upserts)} year(s)."
    st.rerun()


def money_settings_page() -> None:
    st.subheader("Mortgage & income")
    flash = st.session_state.get(FLASH)
    if flash:
        st.success(flash)
    try:
        current = run_in_transaction(mb.fetch_settings)
        years = run_in_transaction(mb.fetch_mortgage_years)
    except (RuntimeError, psycopg2.Error) as error:
        st.error(f"Could not load the settings: {error}")
        return
    _settings_form(current)
    st.divider()
    _mortgage_years(years)
