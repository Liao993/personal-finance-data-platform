"""Save (or Rerun) a month's split: one "saved from YYYY MM" deposit per fund
in the split, plus the house deposit."""
from __future__ import annotations

from decimal import Decimal

import psycopg2  # type: ignore
import streamlit as st  # type: ignore

from backend.transaction_backend import (
    fetch_transaction_deposit_check, insert_transaction_data, resync_month_saving,
)
from models.transaction_models import Transaction
from modules.monthly_stats.middle_layer.saving_accounts import monthly_saving_accounts
from utils.funds import get_funds


def source_note(goal_date) -> str:
    return f"saved from {goal_date.year} {goal_date.month:02d}"


def saving_rows(goal_date, amounts: dict, home_deposit, account, house_fund) -> list[dict]:
    """The rows to write: one deposit per fund of the split (0 included, so
    later edits to the month have a row to change) and the house deposit, all
    to the same account (2026-12-13: one account for everything)."""
    note = source_note(goal_date)
    rows = [dict(date=goal_date, account_name=account, transaction_type="Deposit",
                 amount=amount, fund_category=fund, source_notes=note)
            for fund, amount in amounts.items()]
    rows.append(dict(date=goal_date, account_name=account, transaction_type="Deposit",
                     amount=Decimal(str(home_deposit or 0)), fund_category=house_fund,
                     source_notes=note))
    return rows


def delete_month_saving_deposits(year: int, month: int) -> bool:
    """Delete the month's "saved from" deposits and the "saved from YYYY MM -
    adjustment" withdrawals the database wrote, so Rerun can write them again.
    Deposits and withdrawals added by hand are untouched."""
    from utils.connection import get_db_connection

    conn = get_db_connection()
    if not conn:
        return False
    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            DELETE FROM transactions
            WHERE EXTRACT(YEAR FROM date)  = %s
              AND EXTRACT(MONTH FROM date) = %s
              AND expense_id IS NULL
              AND (
                    (transaction_type = 'Deposit'
                     AND source_notes LIKE 'saved from%%')
                 OR (transaction_type = 'Withdrawal'
                     AND source_notes LIKE 'saved from %% - adjustment')
              )
            """,
            (year, month),
        )
        conn.commit()
        return True
    except psycopg2.Error as e:
        conn.rollback()
        st.error(f"Error deleting saving deposits: {e}")
        return False
    finally:
        cursor.close()
        conn.close()


def save_month(goal_date, amounts: dict, home_deposit, shortfall, rerun: bool = False) -> bool:
    """Write the month's split. ``rerun`` deletes the month's saved split
    first; a first Save refuses when the month is already saved. When the
    month spent more than it earned (``shortfall`` > 0) the database then
    writes the cover fund's "- adjustment" withdrawal."""
    account = monthly_saving_accounts()
    if not account:
        return False
    if not rerun and not fetch_transaction_deposit_check(goal_date.year, goal_date.month).empty:
        st.warning(f"Previous deposits for {goal_date.year}-{goal_date.month:02d} found. "
                   "Use Rerun Calculation instead.")
        return False
    try:
        rows = [Transaction(**row).dict() for row in saving_rows(
            goal_date, amounts, home_deposit, account, get_funds().house)]
    except Exception as e:  # pydantic: an unknown fund or account
        st.error(f"Validation error: {e}")
        return False
    if rerun and not delete_month_saving_deposits(goal_date.year, goal_date.month):
        return False
    failed = [row for row in rows if not insert_transaction_data(row)]
    if failed:
        st.error(f"Failed to insert some transactions: {failed}")
        return False
    if shortfall and shortfall > 0:
        return resync_month_saving(goal_date)
    return True
