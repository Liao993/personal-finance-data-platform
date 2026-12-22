"""Admin > Categories & accounts > Income payers: fix old income rows.

Before payers existed, some income rows may have a company or bank name in
Source. This screen lists every source + payer pair in use; for one pair you
pick the right source and payer, see a preview, and every row with that pair
changes at once (income.source and income.payer). Amounts and dates never
change, so no monthly saving moves.
"""
from __future__ import annotations

import pandas as pd  # type: ignore
import psycopg2  # type: ignore
import streamlit as st  # type: ignore

from backend import settings_backend as sb
from modules.settings.list_editor import run_in_transaction
from utils.reference_data import (
    clear_reference_cache, get_income_payers, get_income_sources, index_of,
)

KEY = "payer_mapping"
NOT_SET = "(not set)"


def pair_label(row: dict) -> str:
    return (f"{row['source']} · payer {row['payer'] or NOT_SET} "
            f"({row['rows']} rows, ${float(row['total']):,.2f})")


def suggested(row: dict, sources: list[str], payers: list[str]) -> tuple[str, str]:
    """(source, payer) to start from. A source that is really a payer's name
    (e.g. "Company A") suggests that payer."""
    payer = row["payer"] or NOT_SET
    source = row["source"]
    if payer == NOT_SET:
        match = next((p for p in payers if p.casefold() == str(source).casefold()), None)
        if match:
            payer = match
    if source not in sources:
        source = sources[0] if sources else source
    return source, payer


def fix_old_income_section() -> None:
    st.subheader("Fix old income rows: source and payer")
    st.caption(
        "Every source and payer pair your income rows use. Pick one, choose the right "
        "**source** (what kind of money) and **payer** (who paid), check the preview, "
        "then apply: all rows with that pair change at once. Only these two fields "
        "change. Back up first (./prod.sh dump) on your real data."
    )
    if notice := st.session_state.pop(f"{KEY}_notice", None):
        st.success(notice)
    try:
        usage = run_in_transaction(sb.income_source_usage)
    except (RuntimeError, psycopg2.Error) as error:
        st.error(f"Could not read the income rows: {error}")
        return
    if not usage:
        st.info("No income recorded yet.")
        return
    table = pd.DataFrame(usage)
    table["payer"] = table["payer"].fillna(NOT_SET)
    table["total"] = table["total"].astype(float)
    st.dataframe(
        table.rename(columns={"source": "Source", "payer": "Payer", "rows": "Rows",
                              "total": "Total", "first": "First", "last": "Last"}),
        hide_index=True, use_container_width=True,
        column_config={"Total": st.column_config.NumberColumn(format="$%,.2f")},
    )
    not_set = sum(r["rows"] for r in usage if not r["payer"])
    if not_set:
        st.caption(f"{not_set} income row(s) have no payer yet.")

    sources = get_income_sources()
    payers = get_income_payers()
    if not payers:
        st.info("Add your payers in the table above first (Company A, Bank A ...).")
    labels = [pair_label(r) for r in usage]
    picked = st.selectbox("Rows to fix", labels, index=None,
                          placeholder="Pick a source · payer pair", key=f"{KEY}_pair")
    if picked is None:
        return
    row = usage[labels.index(picked)]
    start_source, start_payer = suggested(row, sources, payers)
    payer_options = [NOT_SET, *payers]
    c1, c2 = st.columns(2)
    new_source = c1.selectbox("New source (what kind of money)", sources,
                              index=index_of(sources, start_source),
                              key=f"{KEY}_source_{picked}")
    new_payer = c2.selectbox("New payer (who paid)", payer_options,
                             index=index_of(payer_options, start_payer),
                             key=f"{KEY}_payer_{picked}")
    new_payer_value = None if new_payer == NOT_SET else new_payer
    if new_source == row["source"] and new_payer_value == row["payer"]:
        st.info("Pick a different source or payer to change these rows.")
        return

    st.markdown("**Preview**")
    st.dataframe(pd.DataFrame([
        {"Field": "Source", "Now": row["source"], "After": new_source},
        {"Field": "Payer", "Now": row["payer"] or NOT_SET, "After": new_payer},
    ]), hide_index=True, use_container_width=True)
    st.caption(f"{row['rows']} income row(s) dated {row['first']} to {row['last']}, "
               f"total ${float(row['total']):,.2f}. A one-time income's linked "
               "deposit note follows the new source.")
    sure = st.checkbox(f"Change these {row['rows']} row(s)", key=f"{KEY}_sure_{picked}")
    if not st.button("Apply", key=f"{KEY}_apply", disabled=not sure):
        return
    try:
        changed = run_in_transaction(lambda cursor: sb.map_income_rows(
            cursor, row["source"], row["payer"], new_source, new_payer_value))
    except (ValueError, RuntimeError, psycopg2.Error) as error:
        st.error(f"Nothing was changed: {error}")
        return
    clear_reference_cache()
    st.session_state.pop(f"{KEY}_pair", None)
    note = f"Changed {changed} income row(s) to {new_source} · payer {new_payer}."
    if new_source != row["source"] and not any(
            r["source"] == row["source"] for r in usage if r is not row):
        note += (f" No income uses '{row['source']}' any more: delete or hide it in "
                 "Income sources.")
    st.session_state[f"{KEY}_notice"] = note
    st.rerun()
