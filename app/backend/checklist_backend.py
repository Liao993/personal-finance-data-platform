"""Reads and ticks for the Expense Source Checklist and the "Entered so far" box.

Everything is read live from the expense table, so a row saved a moment ago
shows at once (no Monthly Saving run needed).

Rows that come from the house Google Sheet (category House or a house
category) are not statement rows, so they are left out of the per-card counts.
"Regular spending" uses expense_counts_in_monthly_saving(), the same rule the
database triggers and Monthly Saving Calculation use.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

import pandas as pd  # type: ignore
import psycopg2  # type: ignore

from utils.connection import get_db_connection

# Statement rows only: house rows come from the Google Sheet sync.
NOT_HOUSE = "category <> 'House' AND house_category IS NULL"

# Active payment methods, plus inactive ones that still have rows in the months
# shown, in the same order as the payment-method pick-list.
PAYMENT_METHODS_SQL = f"""
    SELECT p.id, p.name
    FROM payment_methods p
    WHERE p.is_active
       OR EXISTS (
            SELECT 1 FROM expense e
            WHERE e.payment_method = p.name
              AND date_trunc('month', e.date)::date = ANY(%s)
              AND {NOT_HOUSE}
       )
    ORDER BY lower(p.name) IN ('other', 'others'), lower(p.name), p.name
"""

CARD_TOTALS_SQL = f"""
    SELECT payment_method,
           date_trunc('month', date)::date AS month,
           COUNT(*) AS n_rows,
           SUM(amount) AS amount
    FROM expense
    WHERE date_trunc('month', date)::date = ANY(%s)
      AND {NOT_HOUSE}
    GROUP BY 1, 2
"""

TICKS_SQL = """
    SELECT payment_method_id, month
    FROM expense_source_checklist
    WHERE month = ANY(%s)
"""

# A month is split once Monthly Saving Calculation saved its
# "saved from YYYY MM" deposits (same test as saving_check_backend).
SPLIT_MONTHS_SQL = """
    SELECT DISTINCT date_trunc('month', date)::date
    FROM transactions
    WHERE date_trunc('month', date)::date = ANY(%s)
      AND source_notes LIKE 'saved from%%'
      AND transaction_type = 'Deposit'
      AND expense_id IS NULL
      AND fund_transfer = FALSE
"""

REGULAR_SPENDING_SQL = """
    SELECT COALESCE(SUM(amount), 0)
    FROM expense
    WHERE date_trunc('month', date)::date = %s
      AND expense_counts_in_monthly_saving(exclude_from_monthly, category,
                                           house_category)
"""

CARD_ROWS_SQL = f"""
    SELECT date, items, amount, category, source_notes, trip,
           traveling_category,
           CASE WHEN exclude_from_monthly THEN target_fund_category END
               AS paid_from_fund
    FROM expense
    WHERE payment_method = %s
      AND date_trunc('month', date)::date = %s
      AND {NOT_HOUSE}
    ORDER BY date, id
"""

CARD_ROW_COLUMNS = [
    "Date", "Item", "Amount", "Category", "Source notes", "Trip",
    "Travel category", "Paid from fund",
]

SET_TICK_SQL = """
    INSERT INTO expense_source_checklist (payment_method_id, month)
    VALUES (%s, %s)
    ON CONFLICT (payment_method_id, month) DO NOTHING
"""

CLEAR_TICK_SQL = """
    DELETE FROM expense_source_checklist
    WHERE payment_method_id = %s AND month = %s
"""


class ChecklistError(RuntimeError):
    """The database could not be read or written."""


def _read(sql: str, params) -> list[tuple]:
    conn = get_db_connection()
    if not conn:
        raise ChecklistError("Database connection failed.")
    try:
        with conn.cursor() as cursor:
            cursor.execute(sql, params)
            return cursor.fetchall()
    except psycopg2.Error as error:
        raise ChecklistError(str(error)) from error
    finally:
        conn.close()


def fetch_payment_methods(months: list[date]) -> list[tuple[int, str]]:
    """[(id, name)] for the checklist rows."""
    return [(pm_id, name) for pm_id, name in _read(PAYMENT_METHODS_SQL, (months,))]


def fetch_card_totals(months: list[date]) -> dict:
    """{(payment method, month): (rows, amount)} for statement rows."""
    return {
        (method, month): (int(n_rows), Decimal(amount))
        for method, month, n_rows, amount in _read(CARD_TOTALS_SQL, (months,))
    }


def fetch_ticks(months: list[date]) -> set[tuple[int, date]]:
    """{(payment method id, month)} that are ticked."""
    return {(pm_id, month) for pm_id, month in _read(TICKS_SQL, (months,))}


def fetch_split_months(months: list[date]) -> set[date]:
    """Months whose "saved from YYYY MM" deposits exist."""
    return {row[0] for row in _read(SPLIT_MONTHS_SQL, (months,))}


def fetch_regular_spending(month: date) -> Decimal:
    """The month's regular spending (what the monthly saving subtracts)."""
    return Decimal(_read(REGULAR_SPENDING_SQL, (month,))[0][0])


def fetch_card_rows(payment_method: str, month: date) -> pd.DataFrame:
    """One card's statement rows for one month, oldest first."""
    rows = _read(CARD_ROWS_SQL, (payment_method, month))
    return pd.DataFrame(rows, columns=CARD_ROW_COLUMNS)


def set_tick(payment_method_id: int, month: date, ticked: bool) -> None:
    """Tick (statement entered) or untick one payment method and month."""
    conn = get_db_connection()
    if not conn:
        raise ChecklistError("Database connection failed.")
    try:
        with conn, conn.cursor() as cursor:
            cursor.execute(
                SET_TICK_SQL if ticked else CLEAR_TICK_SQL,
                (int(payment_method_id), month),
            )
    except psycopg2.Error as error:
        raise ChecklistError(str(error)) from error
    finally:
        conn.close()
