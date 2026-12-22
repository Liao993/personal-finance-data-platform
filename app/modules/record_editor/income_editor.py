"""Admin > Income: filter, review, edit and delete income.

Income with "exclude from monthly" has a linked Deposit transaction. The
database keeps it in step (date, amount, account, fund) and deletes it with
the income, so it is shown here but never edited on its own.
"""
from __future__ import annotations

import pandas as pd  # type: ignore
import streamlit as st  # type: ignore

from modules.saving_feedback import remember_saving_changes, saving_before, show_saving_changes
from backend.financial_editor_backend import delete_income, fetch_income_for_edit, update_income
from backend.record_filters import INCOME_SORTS
from modules.record_editor.common import (
    amount_range, confirm_buttons, date_range, filter_form, id_filter, list_filter,
    preview_changes, records_table, refresh, result_sections, sort_picker,
    summary_section, text_filter, with_none, yes_no,
)
from modules.record_editor.grouping import INCOME_GROUPS
import psycopg2  # type: ignore

from backend import settings_backend as sb
from modules.settings.list_editor import run_in_transaction
from utils.reference_data import (
    get_accounts, get_fund_categories, get_income_payers, get_income_sources, index_of,
)

NOT_SET = "(not set)"

KEY = "income_tab"


def _filters() -> dict:
    values = date_range(KEY)
    values.update(amount_range(KEY))
    values.update(text_filter("Source", "source_contains", f"{KEY}_source"))
    values.update(list_filter(
        "Payer", "payers", f"{KEY}_payers", with_none(get_income_payers()),
        placeholder="Any payer", help="(none) = payer not set yet."))
    values.update(text_filter("Notes", "notes_contains", f"{KEY}_notes"))
    values.update(list_filter(
        "Deposit account", "deposit_accounts", f"{KEY}_accounts",
        with_none(get_accounts(include_inactive=True)), placeholder="Any account"))
    values.update(list_filter(
        "Fund", "fund_categories", f"{KEY}_funds",
        with_none(get_fund_categories(include_inactive=True)), placeholder="Any fund",
        help="Only income that goes straight to a fund has one."))
    values.update(yes_no("Regular income", "regular", f"{KEY}_regular"))
    values.update(yes_no("Monthly saving", "exclude_from_monthly", f"{KEY}_monthly",
                         yes="Excluded (direct to fund)", no="Counted in monthly"))
    values.update(id_filter(KEY))
    return values


def income_editor() -> None:
    st.header("Income")
    st.caption(
        "Income marked \"exclude from monthly\" goes straight to a fund through a "
        "linked deposit. That deposit follows the income: edits and deletes here "
        "update it too."
    )
    filters = filter_form(KEY, _filters)
    if filters is None:
        st.info("Set the filters and press Apply filters.")
        return
    if notice := st.session_state.pop(f"{KEY}_notice", None):
        st.success(notice)
    show_saving_changes("admin_income")

    summary, records = result_sections()
    with records:
        filters = {**filters, **sort_picker(KEY, list(INCOME_SORTS))}
        data = fetch_income_for_edit(filters)
        if data.empty:
            st.info("No income matches these filters.")
            return
        row = records_table(data, KEY, "id", "income", filters,
                            {"exclude_from_monthly": "Excluded from monthly"})
        _bulk_payer(data)
    with summary:
        summary_section(data, KEY, "income", filters, INCOME_GROUPS)
    if row is None:
        return
    income_id = int(row["id"])
    linked = row.get("linked_transaction_id")
    linked = None if pd.isna(linked) else int(linked)

    st.divider()
    st.subheader(f"4. Change income #{income_id}")
    if linked:
        st.caption(f"Linked deposit: transaction #{linked}. It updates with this income.")

    edit_tab, delete_tab = st.tabs(["Edit", "Delete"])
    with edit_tab:
        _edit(row, income_id, linked)
    with delete_tab:
        _delete(row, income_id, linked)


def _edit(row: dict, income_id: int, linked: int | None,
          key: str = KEY, scope: str = "admin_income") -> None:
    with st.form(f"{key}_edit_{income_id}"):
        col1, col2 = st.columns(2)
        with col1:
            new_date = st.date_input("Date", pd.to_datetime(row["date"]).date())
            new_amount = st.number_input("Amount", min_value=0.01,
                                         value=float(row["amount"]), format="%.2f")
            # The record's own source stays selectable even when hidden.
            sources = get_income_sources(keep=row["source"] or None) or ["Other"]
            new_source = st.selectbox("Source (what kind of money)", sources,
                                      index=index_of(sources, row["source"]))
            current_payer = None if pd.isna(row.get("payer")) else row.get("payer")
            payers = [NOT_SET, *get_income_payers(keep=current_payer or None)]
            new_payer = st.selectbox("Payer (who paid)", payers,
                                     index=index_of(payers, current_payer))
            new_regular = st.checkbox("Regular income", value=bool(row["regular"]))
        with col2:
            # The record's own account/fund stay selectable even when inactive.
            accounts = get_accounts(keep=row["deposit_account"] or None)
            new_account = st.selectbox("Deposit account", accounts,
                                       index=index_of(accounts, row["deposit_account"]))
            new_excluded = st.checkbox("Exclude from monthly (direct to a fund)",
                                       value=bool(row["exclude_from_monthly"]))
            funds = get_fund_categories(keep=row["fund_category"] or None)
            new_fund = st.selectbox("Fund (used when excluded)", funds,
                                    index=index_of(funds, row["fund_category"]))
        new_notes = st.text_area("Notes", str(row["notes"] or ""))
        preview = st.form_submit_button("Preview changes")

    if preview:
        st.session_state[f"{key}_pending_update"] = (income_id, {
            "date": new_date, "amount": new_amount, "source": new_source.strip(),
            "payer": None if new_payer == NOT_SET else new_payer,
            "regular": new_regular, "notes": new_notes.strip() or None,
            "deposit_account": new_account, "exclude_from_monthly": new_excluded,
            "fund_category": new_fund if new_excluded else None,
        })

    pending = st.session_state.get(f"{key}_pending_update")
    if not pending or pending[0] != income_id:
        return
    after = pending[1]
    if not preview_changes("Review the change", row, after):
        return
    if linked and not after["exclude_from_monthly"]:
        st.warning(f"Linked deposit #{linked} will be removed: this income will count in monthly saving.")
    elif linked:
        st.caption(f"Linked deposit #{linked} will get the same date, amount, account and fund.")
    elif after["exclude_from_monthly"]:
        st.caption("A linked deposit into the fund will be created.")
    ok, cancel = confirm_buttons(f"{key}_update", "Save income")
    dates = [row["date"], after["date"]]
    before = saving_before(dates) if ok else None
    if ok and update_income(income_id, after):
        remember_saving_changes(scope, dates, before)
        refresh(key, clear_selection=True)
        st.session_state[f"{key}_notice"] = f"Income #{income_id} saved."
        st.rerun()
    if cancel:
        refresh(key)
        st.rerun()


def _delete(row: dict, income_id: int, linked: int | None,
            key: str = KEY, scope: str = "admin_income") -> None:
    message = f"Delete income #{income_id} ({row['source']}, ${float(row['amount']):,.2f})"
    if linked:
        message += f" and its linked deposit #{linked}"
    st.write(message + ".")
    if st.session_state.get(f"{key}_pending_delete") != income_id:
        if st.button("Delete…", key=f"{key}_delete_{income_id}"):
            st.session_state[f"{key}_pending_delete"] = income_id
            st.rerun()
        return
    st.error("This cannot be undone.")
    ok, cancel = confirm_buttons(f"{key}_delete", "Yes, delete")
    before = saving_before([row["date"]]) if ok else None
    if ok and delete_income(income_id):
        remember_saving_changes(scope, [row["date"]], before)
        refresh(key, clear_selection=True)
        st.session_state[f"{key}_notice"] = f"Income #{income_id} deleted."
        st.rerun()
    if cancel:
        refresh(key)
        st.rerun()


def _bulk_payer(data: pd.DataFrame) -> None:
    """Set one payer on every income row the filters found (for example all
    "Salary" rows from 2024 were paid by Company A)."""
    with st.expander(f"Set the payer for all {len(data)} rows shown"):
        st.caption("Filter the rows first (dates, source, payer (none) ...), then pick "
                   "who paid them. Only the payer changes; amounts, dates and "
                   "monthly saving stay as they are.")
        payers = get_income_payers()
        if not payers:
            st.info("Add payers first on Admin > Categories & accounts > Income payers.")
            return
        payer = st.selectbox("Payer", [*payers, NOT_SET], index=None,
                             placeholder="Pick a payer", key=f"{KEY}_bulk_payer",
                             help="(not set) clears the payer.")
        if payer is None:
            return
        ids = [int(i) for i in data["id"]]
        changing = data[data["payer"].fillna(NOT_SET) != payer]
        st.write(f"{len(changing)} of {len(ids)} row(s) would change "
                 f"(total ${pd.to_numeric(changing['amount']).sum():,.2f}).")
        if changing.empty:
            return
        sure = st.checkbox(f"Set payer '{payer}' on these {len(changing)} row(s)",
                           key=f"{KEY}_bulk_sure")
        if not st.button("Set payer", key=f"{KEY}_bulk_go", disabled=not sure):
            return
        try:
            changed = run_in_transaction(lambda cursor: sb.set_income_payer(
                cursor, ids, None if payer == NOT_SET else payer))
        except (ValueError, RuntimeError, psycopg2.Error) as error:
            st.error(f"Nothing was changed: {error}")
            return
        st.session_state.pop(f"{KEY}_bulk_sure", None)
        refresh(KEY, clear_selection=True)
        st.session_state[f"{KEY}_notice"] = f"Payer set on {changed} income row(s)."
        st.rerun()
