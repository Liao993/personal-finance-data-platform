"""Fetch House Information: make the house rows match the Google Sheet."""
from __future__ import annotations

import datetime
import json
import subprocess
from decimal import Decimal

import pandas as pd  # type: ignore
import streamlit as st  # type: ignore
from utils.formatting import money

PIPELINE = "/etl/house_pipeline.py"
RESULT_KEY = "house_sync_result"
FIELDS = {"date": "Date", "items": "Item", "amount": "Price", "house_category": "Category"}


def run_pipeline(*args) -> dict:
    """Run the house ETL in its own process and return its JSON answer."""
    result = subprocess.run(
        ["python", PIPELINE, *args], capture_output=True, text=True, check=False
    )
    if result.returncode != 0:
        message = (result.stderr or result.stdout).strip().splitlines()
        raise RuntimeError(message[-1] if message else "The house sync failed.")
    return json.loads(result.stdout.strip().splitlines()[-1])


def _show_value(field: str, value: str) -> str:
    return money(Decimal(value)) if field == "amount" else (value or "(empty)")


def describe_edit(old: dict, new: dict) -> str:
    """'Price: $95.00 → $120.00', one part per changed field."""
    return "; ".join(
        f"{label}: {_show_value(field, old[field])} → {_show_value(field, new[field])}"
        for field, label in FIELDS.items() if old[field] != new[field]
    )


def _rows(rows: list[dict]) -> None:
    table = pd.DataFrame([{label: _show_value(f, r[f]) for f, label in FIELDS.items()} for r in rows])
    st.dataframe(table, hide_index=True, width="stretch")


def _changes(result: dict) -> None:
    if result["edited"]:
        st.markdown("**Edited**")
        st.dataframe(pd.DataFrame([
            {"Date": e["new"]["date"], "Item": e["new"]["items"], "What changed": describe_edit(e["old"], e["new"])}
            for e in result["edited"]
        ]), hide_index=True, width="stretch")
    if result["added"]:
        st.markdown("**Added**")
        _rows(result["added"])
    if result["removed"]:
        st.markdown("**Removed** (no longer in the sheet)")
        _rows(result["removed"])


def _sheet_notes(result: dict) -> None:
    if result["sheet_duplicates"]:
        st.warning(
            f"{len(result['sheet_duplicates'])} sheet row(s) repeat another row's date, item and price "
            "and are kept only once. Change the item text of a real repeat payment to keep both."
        )
        _rows(result["sheet_duplicates"])
    if result["no_amount_rows"]:
        st.warning(f"No price yet, saved as $0.00: sheet row {', '.join(map(str, result['no_amount_rows']))}.")
    if result["no_date_rows"]:
        st.caption(f"Skipped, no date: sheet row {', '.join(map(str, result['no_date_rows']))}.")


def _run(*args) -> None:
    """Fetch and keep the answer; on an error nothing was written."""
    try:
        with st.spinner("Reading the Google Sheet..."):
            result = run_pipeline(*args)
    except Exception as e:
        st.session_state.pop(RESULT_KEY, None)
        st.error(f"Nothing was changed. {e}")
        return
    result["at"] = datetime.datetime.now().strftime("%H:%M")
    st.session_state[RESULT_KEY] = result


def _forget() -> None:
    st.session_state.pop(RESULT_KEY, None)


def sheet_sync(clicked: bool) -> None:
    """Run the fetch when the button was clicked, then show what it did."""
    if clicked:
        _run("sync")
    result = st.session_state.get(RESULT_KEY)
    if result and result["status"] == "confirm":
        with st.container(border=True):
            st.warning(
                f"{len(result['removed'])} expenses are no longer in the Google Sheet. "
                "Nothing has been changed yet. Update the app and remove them?"
            )
            _changes(result)
            _sheet_notes(result)
            col_apply, col_cancel = st.columns(2)
            apply = col_apply.button("Update and remove them", type="primary", width="stretch")
            col_cancel.button("Cancel", width="stretch", on_click=_forget)
        if apply:
            _run("apply", result["fingerprint"])
            if RESULT_KEY in st.session_state:
                st.rerun()
        return
    if not result:
        return

    counts = [len(result[k]) for k in ("added", "edited", "removed")]
    if any(counts):
        st.success(
            f"Updated from the Google Sheet at {result['at']}: {counts[0]} added, {counts[1]} edited, "
            f"{counts[2]} removed, {result['unchanged']} unchanged."
        )
        with st.expander("What changed", expanded=True):
            _changes(result)
    else:
        st.success(f"Already up to date at {result['at']}: all {result['unchanged']} sheet rows match.")
    _sheet_notes(result)
    st.button("Hide this message", on_click=_forget)
