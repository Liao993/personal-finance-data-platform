"""Admin > Transactions: filter, review, edit and delete transactions.

Every transaction is listed, linked ones included. A row linked to an
expense (fund withdrawal) or an income (direct deposit) is never changed on
its own: picking it shows its source record and every linked row, and the
edit or delete goes through that source record (the same editor as the
Expenses / Income tab). The database then syncs or cascades the linked rows,
and its guard still blocks direct changes.
Paired transfers (Transfer Out/In, fund movements) are saved and deleted as
a pair.
"""
from __future__ import annotations

import pandas as pd  # type: ignore
import streamlit as st  # type: ignore

from backend.financial_editor_backend import (
    delete_transaction, fetch_transaction_pair_for_display,
    fetch_income_for_edit, fetch_income_linked_transactions,
    fetch_transactions_for_edit, update_transaction,
)
from backend.record_filters import LINK_KINDS, TRANSACTION_SORTS
from backend.trip_backend import fetch_all_trips
from modules.record_editor.common import (
    amount_range, confirm_buttons, date_range, filter_form, id_filter, list_filter,
    preview_changes, records_table, refresh, result_sections, sort_picker,
    summary_section, text_filter, with_none, yes_no,
)
from modules.record_editor import expense_editor, income_editor
from modules.record_editor.grouping import TRANSACTION_GROUPS
from modules.record_editor.expense_editor import build_trip_options
from modules.saving_feedback import show_saving_changes
from utils.reference_data import get_accounts, get_fund_categories, index_of

KEY = "transaction_tab"
SCOPE = "admin_transaction"
EXPENSE, INCOME = "expense", "income"
TYPES = ["Deposit", "Withdrawal", "Transfer In", "Transfer Out"]


def _filters() -> dict:
    accounts = get_accounts(include_inactive=True)
    values = date_range(KEY)
    values.update(amount_range(KEY))
    values.update(list_filter("Type", "transaction_types", f"{KEY}_types", TYPES,
                              placeholder="Any type"))
    values.update(list_filter("Account", "accounts", f"{KEY}_accounts", accounts,
                              placeholder="Any account"))
    values.update(list_filter("Transfer to account", "transfer_to_accounts", f"{KEY}_targets",
                              accounts, placeholder="Any account",
                              help="Only Transfer Out rows have one."))
    values.update(list_filter(
        "Fund", "fund_categories", f"{KEY}_funds",
        with_none(get_fund_categories(include_inactive=True)), placeholder="Any fund"))
    values.update(yes_no("Fund-to-fund movement", "fund_movement", f"{KEY}_movement"))
    values.update(list_filter("Linked to", "linked_to", f"{KEY}_linked", list(LINK_KINDS),
                              placeholder="Anything",
                              help="The record that made the transaction."))
    values.update(text_filter("Notes", "notes_contains", f"{KEY}_notes"))
    values.update(list_filter(
        "Trip", "trips", f"{KEY}_trips",
        with_none(build_trip_options(fetch_all_trips())[1:]),
        placeholder="Any trip", help="(none) = transactions without a trip."))
    values.update(id_filter(KEY))
    return values


def _paired_after(row: dict, related: dict, after: dict) -> dict:
    """What the other side of a pair looks like after saving."""
    amount = abs(float(after["amount"]))
    if row["transaction_type"] == "Transfer Out":
        return {**related, "date": after["date"], "account_name": after["transfer_to_account"],
                "amount": amount, "fund_category": after["fund_category"],
                "transfer_to_account": None}
    if row["transaction_type"] == "Transfer In":
        return {**related, "date": after["date"], "account_name": related["account_name"],
                "amount": -amount, "fund_category": after["fund_category"],
                "transfer_to_account": after["account_name"]}
    return {**related, "date": after["date"], "account_name": after["account_name"],
            "amount": amount if row["transaction_type"] == "Withdrawal" else -amount}


def transaction_editor() -> None:
    st.header("Transactions")
    st.caption(
        "All transactions, including the ones linked to an expense or income. "
        "A linked row is changed through its expense or income: pick it to see "
        "both, then edit or delete the source and every linked row follows."
    )
    filters = filter_form(KEY, _filters)
    if filters is None:
        st.info("Set the filters and press Apply filters.")
        return
    if notice := st.session_state.pop(f"{KEY}_notice", None):
        st.success(notice)
    show_saving_changes(SCOPE)

    summary, records = result_sections()
    with records:
        filters = {**filters, **sort_picker(KEY, list(TRANSACTION_SORTS))}
        data = fetch_transactions_for_edit(filters)
        if data.empty:
            st.info("No transactions match these filters.")
            return
        shown = data.drop(columns=["income_id", "expense_id", "transfer_group_id"])
        row = records_table(shown, KEY, "transaction_id", "transactions", filters)
    with summary:
        summary_section(shown, KEY, "transactions", filters, TRANSACTION_GROUPS,
                        total_label="net (deposits minus withdrawals)")
    if row is None:
        return
    full = data[data["transaction_id"] == row["transaction_id"]].iloc[0].to_dict()
    transaction_id = int(full["transaction_id"])

    st.divider()
    st.subheader(f"4. Change transaction #{transaction_id}")
    if pd.notna(full.get("expense_id")):
        _linked_source(EXPENSE, int(full["expense_id"]), transaction_id)
        return
    if pd.notna(full.get("income_id")):
        _linked_source(INCOME, int(full["income_id"]), transaction_id)
        return
    if full["linked_to"] == "Monthly saving split":
        st.caption("Written by Monthly Saving Calculation. Rerun there replaces it, and "
                   "expense or income changes in that month adjust it automatically.")

    related = fetch_transaction_pair_for_display(transaction_id)
    paired = full["transaction_type"] in ("Transfer Out", "Transfer In") or bool(full["fund_transfer"])
    if related:
        st.caption(f"Paired with transaction #{related['transaction_id']}: saving or deleting "
                   "changes both.")
        st.dataframe(pd.DataFrame([related]), hide_index=True, use_container_width=True)
    elif paired:
        st.warning("The other side of this transfer was not found, so it cannot be "
                   "edited or deleted here.")
        return

    edit_tab, delete_tab = st.tabs(["Edit", "Delete"])
    with edit_tab:
        _edit(full, transaction_id, related)
    with delete_tab:
        _delete(full, transaction_id, related)


def _edit(row: dict, transaction_id: int, related: dict | None) -> None:
    with st.form(f"{KEY}_edit_{transaction_id}"):
        col1, col2 = st.columns(2)
        with col1:
            new_date = st.date_input("Date", pd.to_datetime(row["date"]).date())
            accounts = get_accounts(keep=str(row["account_name"]))
            new_account = st.selectbox("Account", accounts,
                                       index=index_of(accounts, row["account_name"]))
            new_amount = st.number_input("Amount", min_value=0.01,
                                         value=abs(float(row["amount"])), format="%.2f")
        with col2:
            funds = get_fund_categories(keep=row["fund_category"] or None)
            new_fund = st.selectbox("Fund", funds, index=index_of(funds, row["fund_category"]),
                                    disabled=bool(row["fund_transfer"]))
            targets = [a for a in accounts if a != new_account] + [None]
            target = row["transfer_to_account"] if row["transfer_to_account"] in targets else None
            new_target = st.selectbox("Transfer to account", targets,
                                      index=targets.index(target),
                                      disabled=row["transaction_type"] != "Transfer Out")
        new_notes = st.text_area("Notes", str(row["source_notes"] or ""))
        preview = st.form_submit_button("Preview changes")

    if preview:
        st.session_state[f"{KEY}_pending_update"] = (transaction_id, {
            "date": new_date, "account_name": new_account, "amount": new_amount,
            "fund_category": row["fund_category"] if row["fund_transfer"] else new_fund,
            "transfer_to_account": new_target if row["transaction_type"] == "Transfer Out"
            else row["transfer_to_account"],
            "source_notes": new_notes.strip() or None,
        })

    pending = st.session_state.get(f"{KEY}_pending_update")
    if not pending or pending[0] != transaction_id:
        return
    after = pending[1]
    shown_before = {**row, "amount": abs(float(row["amount"]))}
    if not preview_changes("Review the change", shown_before, after):
        return
    if related:
        preview_changes(f"Paired transaction #{related['transaction_id']}",
                        related, _paired_after(row, related, after))
    ok, cancel = confirm_buttons(f"{KEY}_update", "Save transaction")
    if ok and update_transaction(transaction_id, after):
        refresh(KEY, clear_selection=True)
        st.session_state[f"{KEY}_notice"] = f"Transaction #{transaction_id} saved."
        st.rerun()
    if cancel:
        refresh(KEY)
        st.rerun()


def _delete(row: dict, transaction_id: int, related: dict | None) -> None:
    message = (f"Delete transaction #{transaction_id} ({row['transaction_type']}, "
               f"${abs(float(row['amount'])):,.2f})")
    if related:
        message += f" and its paired transaction #{related['transaction_id']}"
    st.write(message + ".")
    if st.session_state.get(f"{KEY}_pending_delete") != transaction_id:
        if st.button("Delete…", key=f"{KEY}_delete_{transaction_id}"):
            st.session_state[f"{KEY}_pending_delete"] = transaction_id
            st.rerun()
        return
    st.error("This cannot be undone.")
    ok, cancel = confirm_buttons(f"{KEY}_delete", "Yes, delete")
    if ok and delete_transaction(transaction_id):
        refresh(KEY, clear_selection=True)
        st.session_state[f"{KEY}_notice"] = f"Transaction #{transaction_id} deleted."
        st.rerun()
    if cancel:
        refresh(KEY)
        st.rerun()


def linked_source_labels(kind: str, source_id: int) -> dict:
    """Words for a linked row's source record (expense or income)."""
    if kind == EXPENSE:
        return {
            "title": f"expense #{source_id}",
            "edit": "Edit the expense",
            "delete": "Delete the expense and its withdrawals",
            "rows": "Its fund withdrawals",
            "follow": "The withdrawal(s) below follow it: date, amount, funds, notes and "
                      "trip changes update them, unticking fund withdrawal removes them, "
                      "and deleting the expense deletes them.",
        }
    return {
        "title": f"income #{source_id}",
        "edit": "Edit the income",
        "delete": "Delete the income and its deposit",
        "rows": "Its direct deposit",
        "follow": "The deposit below follows it: date, amount, account and fund changes "
                  "update it, unticking exclude from monthly removes it, and deleting "
                  "the income deletes it.",
    }


def _linked_source(kind: str, source_id: int, transaction_id: int) -> None:
    """A linked transaction: show its source record and all its linked rows,
    then edit or delete the source (never the transaction on its own)."""
    labels = linked_source_labels(kind, source_id)
    if kind == EXPENSE:
        source = expense_editor.fetch_expenses_for_edit({"id": source_id})
        linked = expense_editor.fetch_linked_transactions(source_id)
    else:
        source = fetch_income_for_edit({"id": source_id})
        linked = fetch_income_linked_transactions(source_id)
    if source.empty:
        st.warning(f"Linked to {labels['title']}, which was not found.")
        return

    st.info(f"Linked to **{labels['title']}**. Change it through that record. "
            + labels["follow"])
    row = source.iloc[0].to_dict()
    st.markdown(f"**Source: {labels['title']}**")
    shown = source.drop(columns=["linked_transaction_total"], errors="ignore")
    st.dataframe(shown, hide_index=True, use_container_width=True)
    st.markdown(f"**{labels['rows']}** (the one you picked is #{transaction_id})")
    st.dataframe(linked, hide_index=True, use_container_width=True)

    edit_tab, delete_tab = st.tabs([labels["edit"], labels["delete"]])
    if kind == EXPENSE:
        with edit_tab:
            expense_editor._edit(row, source_id, linked, key=KEY, scope=SCOPE)
        with delete_tab:
            expense_editor._delete(row, source_id, linked, key=KEY, scope=SCOPE)
    else:
        deposit = int(linked["transaction_id"].iloc[0]) if not linked.empty else None
        with edit_tab:
            income_editor._edit(row, source_id, deposit, key=KEY, scope=SCOPE)
        with delete_tab:
            income_editor._delete(row, source_id, deposit, key=KEY, scope=SCOPE)
