from __future__ import annotations

import streamlit as st  # type: ignore
import pandas as pd  # type: ignore
from datetime import date
from utils.connection import get_db_connection
import psycopg2  # type: ignore
from modules.expense_input.components.expense_form import TRAVEL_CATEGORY_HELP, travel_label
from utils.reference_data import (
    get_expense_categories,
    get_expense_fund_categories,
    get_fund_categories,
    get_payment_methods,
    get_travel_categories,
    index_of,
)
from utils.expense_rules import travel_fund_error
from modules.saving_feedback import remember_saving_changes, saving_before, show_saving_changes
from backend.record_filters import EXPENSE_SORTS, expense_query
from modules.record_editor.common import (
    amount_range, confirm_buttons, date_range, filter_form, id_filter, list_filter,
    preview_changes, records_table, refresh, result_sections, sort_picker,
    summary_section, text_filter, with_none, yes_no,
)
from modules.record_editor.grouping import EXPENSE_GROUPS
from backend.trip_backend import fetch_all_trips
from utils.funds import get_funds
from utils.trip_names import TRIP_FORMAT_HELP, trip_name_warning



def _text_or_none(value):
    """A cell value as text, or None for NULL / NaN."""
    return None if pd.isna(value) or not str(value).strip() else str(value)


def build_trip_options(trips, current_trip=None):
    """[None] + trips as text, in the given order (latest trip first, from
    fetch_all_trips), blanks and repeats removed. The record's own trip is
    added at the end when the list does not have it."""
    ordered = []
    for trip in list(trips) + [current_trip]:
        if trip is None or pd.isna(trip):
            continue
        text = str(trip).strip()
        if text and text not in ordered:
            ordered.append(text)
    return [None] + ordered


# ─────────────────────────────────────────────
# Backend helpers
# ─────────────────────────────────────────────

def fetch_expenses_for_edit(filters: dict) -> pd.DataFrame:
    """Expense rows for the Admin Expenses tab (see backend.record_filters)."""
    conn = get_db_connection()
    if not conn:
        return pd.DataFrame()
    cursor = conn.cursor()
    try:
        cursor.execute(*expense_query(filters))
        cols = [d[0] for d in cursor.description]
        return pd.DataFrame(cursor.fetchall(), columns=cols)
    except psycopg2.Error as e:
        st.error(f"Error fetching expenses: {e}")
        return pd.DataFrame()
    finally:
        cursor.close()
        conn.close()


def update_expense(
    expense_id: int,
    new_date: date,
    new_items: str,
    new_amount: float,
    new_category: str,
    new_traveling_category: str | None,
    new_trip: str | None,
    new_payment_method: str,
    source_notes: str,
    exclude_from_monthly: bool,
    target_fund_category: str | None,
    split_fund_category_1: str | None,
    split_amount_1: float,
) -> bool:
    """Update all editor fields; the database syncs linked fund withdrawals."""
    if not new_items.strip():
        st.error("Items cannot be empty.")
        return False
    travel_error = travel_fund_error(new_category, exclude_from_monthly)
    if travel_error:
        st.error(travel_error)
        return False
    if exclude_from_monthly and not target_fund_category:
        st.error("Select a primary target fund when Fund Withdrawal Required is checked.")
        return False
    if split_fund_category_1 and split_amount_1 <= 0:
        st.error("Secondary fund amount must be greater than 0.")
        return False
    if not split_fund_category_1 and split_amount_1 > 0:
        st.error("Select a secondary fund for the secondary amount.")
        return False
    if split_amount_1 >= new_amount and split_fund_category_1:
        st.error("Secondary fund amount must be smaller than the expense amount.")
        return False

    conn = get_db_connection()
    if not conn:
        return False
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT date, category, exclude_from_monthly
            FROM expense WHERE id = %s FOR UPDATE
            """,
            (expense_id,),
        )
        old_row = cursor.fetchone()
        if old_row is None:
            st.error(f"Expense #{expense_id} was not found.")
            conn.rollback()
            return False

        cursor.execute(
            """
            UPDATE expense
            SET date = %s, items = %s, amount = %s, category = %s,
                traveling_category = %s, trip = %s, payment_method = %s,
                source_notes = %s, exclude_from_monthly = %s,
                target_fund_category = %s, split_fund_category_1 = %s,
                split_amount_1 = %s
            WHERE id = %s
            """,
            (
                new_date, new_items.strip(), new_amount, new_category,
                new_traveling_category, new_trip, new_payment_method,
                source_notes.strip() or None, exclude_from_monthly,
                target_fund_category if exclude_from_monthly else None,
                split_fund_category_1 if exclude_from_monthly else None,
                split_amount_1 if exclude_from_monthly else 0.0,
                expense_id,
            ),
        )

        # The database trigger (expense_withdrawal_sync_trigger) keeps the
        # linked fund withdrawals in step: date, amount, funds, tick, notes.
        conn.commit()
        return True
    except ValueError as e:
        conn.rollback()
        st.error(str(e))
        return False
    except psycopg2.Error as e:
        conn.rollback()
        st.error(f"Error updating expense details: {e}")
        return False
    finally:
        cursor.close()
        conn.close()


def delete_expense(expense_id: int) -> bool:
    """
    Delete expense. Linked transactions are auto-deleted via ON DELETE CASCADE
    on the expense_id foreign key in the transactions table.
    """
    conn = get_db_connection()
    if not conn:
        return False
    try:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM expense WHERE id = %s", (expense_id,))
        conn.commit()
        return True
    except psycopg2.Error as e:
        conn.rollback()
        st.error(f"Error deleting expense: {e}")
        return False
    finally:
        cursor.close()
        conn.close()


def fetch_linked_transactions(expense_id: int) -> pd.DataFrame:
    conn = get_db_connection()
    if not conn:
        return pd.DataFrame()
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT transaction_id, fund_category, amount, source_notes, date
            FROM transactions
            WHERE expense_id = %s
            ORDER BY transaction_id
            """,
            (expense_id,)
        )
        cols = [d[0] for d in cursor.description]
        linked_df = pd.DataFrame(cursor.fetchall(), columns=cols)
        if not linked_df.empty:
            linked_df["amount"] = pd.to_numeric(
                linked_df["amount"], errors="coerce"
            ).fillna(0.0).astype(float)
        return linked_df
    except psycopg2.Error as e:
        st.error(f"Error fetching linked transactions: {e}")
        return pd.DataFrame()
    finally:
        cursor.close()
        conn.close()


# ─────────────────────────────────────────────
# Page: Admin > Expenses
# Filter -> Apply filters -> click a row -> Edit (preview, save) or Delete.
# ─────────────────────────────────────────────

KEY = "expense_tab"


def _filters() -> dict:
    values = date_range(KEY)
    values.update(amount_range(KEY))
    values.update(text_filter("Items", "items_contains", f"{KEY}_items"))
    values.update(text_filter("Notes", "notes_contains", f"{KEY}_notes"))
    values.update(list_filter(
        "Category", "categories", f"{KEY}_categories",
        get_expense_categories(include_system=True, include_inactive=True),
        placeholder="Any category"))
    values.update(list_filter(
        "Payment method", "payment_methods", f"{KEY}_payments",
        with_none(get_payment_methods(include_inactive=True)),
        placeholder="Any payment method"))
    values.update(yes_no("Fund withdrawal", "fund_withdrawal", f"{KEY}_fund_wd",
                         help="Yes = paid from a fund."))
    values.update(list_filter(
        "Fund", "fund_categories", f"{KEY}_funds", get_fund_categories(include_inactive=True),
        placeholder="Any fund", help="The fund that paid, first or second. Only fund "
                                     "withdrawals have one."))
    values.update(list_filter(
        "Trip", "trips", f"{KEY}_trips",
        with_none(build_trip_options(fetch_all_trips())[1:]), placeholder="Any trip",
        help="Only traveling expenses have one."))
    values.update(list_filter(
        "Traveling category", "traveling_categories", f"{KEY}_travel",
        with_none(get_travel_categories()), placeholder="Any traveling category",
        help="Only traveling expenses have one."))
    values.update(id_filter(KEY))
    return values


def _withdrawal_plan(values: dict) -> list[tuple[str, float]]:
    """The linked withdrawals the database will keep for these values."""
    if not values["exclude_from_monthly"]:
        return []
    secondary = min(values["split_amount_1"], values["amount"]) if values["split_fund_category_1"] else 0.0
    plan = []
    if values["amount"] - secondary > 0:
        plan.append((values["target_fund_category"], round(values["amount"] - secondary, 2)))
    if secondary > 0:
        plan.append((values["split_fund_category_1"], round(secondary, 2)))
    return plan


def _validation_errors(values: dict) -> list[str]:
    errors = []
    if not values["items"].strip():
        errors.append("Items cannot be empty.")
    if values["category"] == "Traveling":
        if not values["traveling_category"]:
            errors.append("Traveling expenses need a Traveling category.")
        if not values["trip"]:
            errors.append("Traveling expenses need a Trip.")
    travel_error = travel_fund_error(values["category"], values["exclude_from_monthly"])
    if travel_error:
        errors.append(travel_error)
    if values["exclude_from_monthly"] and not values["target_fund_category"]:
        errors.append("Fund withdrawal needs a primary fund.")
    if values["split_fund_category_1"] and values["split_amount_1"] <= 0:
        errors.append("Secondary fund amount must be greater than 0.")
    if not values["split_fund_category_1"] and values["split_amount_1"] > 0:
        errors.append("Select a secondary fund for the secondary amount.")
    if values["split_fund_category_1"] and values["split_amount_1"] >= values["amount"]:
        errors.append("Secondary fund amount must be smaller than the expense amount.")
    return errors


def expense_editor_page():
    st.header("Expenses")
    st.caption(
        "An expense with \"fund withdrawal\" is paid from a fund through linked "
        "withdrawal transaction(s). They follow the expense: date, amount, funds, "
        "notes and trip changes update them, and deleting the expense deletes them."
    )
    filters = filter_form(KEY, _filters, days=90)
    if filters is None:
        st.info("Set the filters and press Apply filters.")
        return
    if notice := st.session_state.pop(f"{KEY}_notice", None):
        st.success(notice)
    show_saving_changes("admin_expense")

    summary, records = result_sections()
    with records:
        filters = {**filters, **sort_picker(KEY, list(EXPENSE_SORTS))}
        data = fetch_expenses_for_edit(filters)
        if data.empty:
            st.info("No expenses match these filters.")
            return
        shown = data.drop(columns=["linked_transaction_total"])
        row = records_table(shown, KEY, "id", "expenses", filters,
                            {"exclude_from_monthly": "Fund withdrawal"})
    with summary:
        summary_section(shown, KEY, "expenses", filters, EXPENSE_GROUPS)
    if row is None:
        return
    expense_id = int(row["id"])

    st.divider()
    st.subheader(f"4. Change expense #{expense_id}")
    linked = fetch_linked_transactions(expense_id)
    if not linked.empty:
        st.caption("Linked fund withdrawals (they follow this expense):")
        st.dataframe(linked, hide_index=True, use_container_width=True)

    edit_tab, delete_tab = st.tabs(["Edit", "Delete"])
    with edit_tab:
        _edit(row, expense_id, linked)
    with delete_tab:
        _delete(row, expense_id, linked)


def _edit(row: dict, expense_id: int, linked: pd.DataFrame,
          key: str = KEY, scope: str = "admin_expense") -> None:
    current_trip = _text_or_none(row["trip"])
    with st.form(f"{key}_edit_{expense_id}"):
        col1, col2 = st.columns(2)
        with col1:
            new_date = st.date_input("Date", pd.to_datetime(row["date"]).date())
            new_items = st.text_input("Items", row["items"] or "")
            new_amount = st.number_input("Amount", min_value=0.0,
                                         value=float(row["amount"]), format="%.2f")
            new_notes = st.text_input("Source notes", row["source_notes"] or "")
        with col2:
            # The record's own category and card stay selectable even when
            # inactive or import-only (House), so saving never changes them.
            categories = get_expense_categories(include_system=True, keep=row["category"])
            new_category = st.selectbox("Category", categories,
                                        index=index_of(categories, row["category"]))
            payments = get_payment_methods(keep=_text_or_none(row["payment_method"]))
            new_payment = st.selectbox("Payment method", payments,
                                       index=index_of(payments, _text_or_none(row["payment_method"])))

        st.markdown("**Traveling** (only saved when the category is Traveling)")
        col1, col2, col3 = st.columns(3)
        with col1:
            travel_options = get_travel_categories(keep=_text_or_none(row["traveling_category"])) + [None]
            new_travel_category = st.selectbox(
                "Traveling category (where you paid)", travel_options,
                index=index_of(travel_options, _text_or_none(row["traveling_category"])),
                format_func=travel_label, help=TRAVEL_CATEGORY_HELP)
        with col2:
            trips = build_trip_options(fetch_all_trips(), current_trip)[1:] + [None]
            picked_trip = st.selectbox("Trip", trips, index=trips.index(current_trip))
        with col3:
            typed_trip = st.text_input("Or a new trip", placeholder="Vancouver-102026",
                                       help="Leave empty to use the trip on the left. "
                                            "Format: " + TRIP_FORMAT_HELP)
        new_trip = typed_trip.strip() or picked_trip
        new_trip_typed = bool(typed_trip.strip())

        st.markdown("**Fund withdrawal** (paid from a fund, left out of monthly spending). "
                    "Traveling: the travel fund = paid by me, any other fund = paid by others.")
        col1, col2, col3, col4 = st.columns(4)
        with col1:
            new_exclude = st.checkbox("Fund withdrawal required",
                                      value=bool(row["exclude_from_monthly"]))
        funds = get_expense_fund_categories() + [None]
        with col2:
            target = _text_or_none(row["target_fund_category"])
            if target and target not in funds:
                funds.insert(0, target)
            # No fund yet: suggest the travel fund (only saved if the tick is on).
            default_target = target or get_funds().travel
            new_target = st.selectbox("Primary fund", funds,
                                      index=index_of(funds, default_target, funds.index(target)))
        with col3:
            split = _text_or_none(row["split_fund_category_1"])
            if split and split not in funds:
                funds.insert(0, split)
            new_split = st.selectbox("Secondary fund", funds, index=funds.index(split))
        with col4:
            new_split_amount = st.number_input("Secondary amount", min_value=0.0, format="%.2f",
                                               value=float(row["split_amount_1"] or 0.0))
        preview = st.form_submit_button("Preview changes")

    if preview and new_trip_typed and (name_warning := trip_name_warning(new_trip)):
        st.warning(name_warning)
        st.session_state.pop(f"{key}_pending_update", None)
        return
    if preview:
        traveling = new_category == "Traveling"
        st.session_state[f"{key}_pending_update"] = (expense_id, {
            "date": new_date, "items": new_items.strip(), "amount": new_amount,
            "category": new_category, "payment_method": new_payment,
            "source_notes": new_notes.strip() or None,
            "traveling_category": new_travel_category if traveling else None,
            "trip": new_trip if traveling else None,
            "exclude_from_monthly": new_exclude,
            "target_fund_category": new_target if new_exclude else None,
            "split_fund_category_1": new_split if new_exclude else None,
            "split_amount_1": new_split_amount if new_exclude and new_split else 0.0,
        })

    pending = st.session_state.get(f"{key}_pending_update")
    if not pending or pending[0] != expense_id:
        return
    after = pending[1]
    errors = _validation_errors(after)
    if errors:
        for error in errors:
            st.error(error)
        return
    if not preview_changes("Review the change", row, after):
        return
    plan = _withdrawal_plan(after)
    if plan:
        st.caption("Linked withdrawals after saving: " + ", ".join(
            f"{fund} ${amount:,.2f}" for fund, amount in plan) + f" on {after['date']}.")
    elif not linked.empty:
        st.warning("Its linked fund withdrawal(s) will be removed: this expense will count "
                   "in monthly spending.")
    ok, cancel = confirm_buttons(f"{key}_update", "Save expense")
    if ok:
        dates = [row["date"], after["date"]]
        before = saving_before(dates)
        saved = update_expense(
            expense_id, after["date"], after["items"], after["amount"], after["category"],
            after["traveling_category"], after["trip"], after["payment_method"],
            after["source_notes"] or "", after["exclude_from_monthly"],
            after["target_fund_category"], after["split_fund_category_1"],
            after["split_amount_1"],
        )
        if saved:
            refresh(key, clear_selection=True)
            st.session_state[f"{key}_notice"] = f"Expense #{expense_id} saved."
            remember_saving_changes(scope, dates, before)
            st.rerun()
    if cancel:
        refresh(key)
        st.rerun()


def _delete(row: dict, expense_id: int, linked: pd.DataFrame,
            key: str = KEY, scope: str = "admin_expense") -> None:
    message = f"Delete expense #{expense_id} ({row['items']}, ${float(row['amount']):,.2f})"
    if not linked.empty:
        ids = ", ".join(f"#{int(i)}" for i in linked["transaction_id"])
        message += f" and its linked withdrawal(s) {ids}"
    st.write(message + ".")
    if st.session_state.get(f"{key}_pending_delete") != expense_id:
        if st.button("Delete…", key=f"{key}_delete_{expense_id}"):
            st.session_state[f"{key}_pending_delete"] = expense_id
            st.rerun()
        return
    st.error("This cannot be undone.")
    ok, cancel = confirm_buttons(f"{key}_delete", "Yes, delete")
    before = saving_before([row["date"]]) if ok else None
    if ok and delete_expense(expense_id):
        remember_saving_changes(scope, [row["date"]], before)
        refresh(key, clear_selection=True)
        st.session_state[f"{key}_notice"] = f"Expense #{expense_id} deleted."
        st.rerun()
    if cancel:
        refresh(key)
        st.rerun()


if __name__ == "__main__":
    expense_editor_page()
