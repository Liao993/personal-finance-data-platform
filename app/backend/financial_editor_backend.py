from __future__ import annotations

import uuid

import pandas as pd  # type: ignore
import psycopg2  # type: ignore
import streamlit as st  # type: ignore

from backend.record_filters import income_query, transaction_query
from utils.connection import get_db_connection


def _fetch_dataframe(query: str, params=()) -> pd.DataFrame:
    conn = get_db_connection()
    if not conn:
        return pd.DataFrame()
    cursor = conn.cursor()
    try:
        cursor.execute(query, params)
        columns = [column[0] for column in cursor.description]
        return pd.DataFrame(cursor.fetchall(), columns=columns)
    except psycopg2.Error as exc:
        st.error(f"Database read failed: {exc}")
        return pd.DataFrame()
    finally:
        cursor.close()
        conn.close()


RECORD_YEARS_SQL = """
    SELECT DISTINCT EXTRACT(YEAR FROM d)::int AS year FROM (
        SELECT date AS d FROM income
        UNION ALL SELECT date FROM expense
        UNION ALL SELECT date FROM transactions
    ) x
    WHERE d IS NOT NULL
    ORDER BY 1 DESC
"""


def fetch_record_years() -> list[int]:
    """Years that have any income, expense or transaction, latest first."""
    df = _fetch_dataframe(RECORD_YEARS_SQL)
    return [int(y) for y in df["year"]] if not df.empty else []


def fetch_income_for_edit(filters: dict) -> pd.DataFrame:
    """Income rows for the Admin Income tab (see backend.record_filters)."""
    return _fetch_dataframe(*income_query(filters))


def fetch_transactions_for_edit(filters: dict) -> pd.DataFrame:
    """All transactions, linked ones included, for the Admin Transactions tab."""
    return _fetch_dataframe(*transaction_query(filters))


def fetch_income_linked_transactions(income_id: int) -> pd.DataFrame:
    """The deposit(s) linked to an income, for the Transactions tab preview."""
    return _fetch_dataframe(
        "SELECT transaction_id, date, account_name, transaction_type, amount, "
        "fund_category, source_notes FROM transactions "
        "WHERE income_id = %s ORDER BY transaction_id",
        (income_id,),
    )


def _refuse_linked(row: dict) -> None:
    """Linked rows follow their expense or income (the database guards this too)."""
    if row.get("expense_id") is not None:
        raise ValueError(f"Transaction is linked to expense #{row['expense_id']}. "
                         "Edit or delete that expense in the Expenses tab instead.")
    if row.get("income_id") is not None:
        raise ValueError(f"Transaction is linked to income #{row['income_id']}. "
                         "Edit or delete that income in the Income tab instead.")


def update_income(income_id: int, values: dict) -> bool:
    if float(values["amount"]) <= 0 or not str(values["source"]).strip():
        st.error("Income source is required and amount must be greater than zero.")
        return False
    conn = get_db_connection()
    if not conn:
        return False
    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            UPDATE income
            SET date = %s, amount = %s, source = %s, payer = %s, regular = %s,
                notes = %s, deposit_account = %s,
                exclude_from_monthly = %s, fund_category = %s
            WHERE id = %s
            """,
            (values["date"], values["amount"], str(values["source"]).strip(),
             values.get("payer") or None,
             values["regular"], values.get("notes") or None,
             values.get("deposit_account"), values["exclude_from_monthly"],
             values.get("fund_category"), income_id),
        )
        if cursor.rowcount != 1:
            raise ValueError(f"Income #{income_id} was not found.")
        conn.commit()
        return True
    except (psycopg2.Error, ValueError) as exc:
        conn.rollback()
        st.error(f"Income update failed: {exc}")
        return False
    finally:
        cursor.close()
        conn.close()


def _delete_by_id(table: str, key: str, value: int, label: str) -> bool:
    conn = get_db_connection()
    if not conn:
        return False
    cursor = conn.cursor()
    try:
        cursor.execute(f"DELETE FROM {table} WHERE {key} = %s", (value,))
        if cursor.rowcount != 1:
            raise ValueError(f"{label.title()} #{value} was not found.")
        conn.commit()
        return True
    except (psycopg2.Error, ValueError) as exc:
        conn.rollback()
        st.error(f"{label.title()} deletion failed: {exc}")
        return False
    finally:
        cursor.close()
        conn.close()


def delete_income(income_id: int) -> bool:
    return _delete_by_id("income", "id", income_id, "income")


def _row_from_cursor(cursor) -> dict | None:
    row = cursor.fetchone()
    if row is None:
        return None
    return dict(zip([column[0] for column in cursor.description], row))


def _unique_row_from_cursor(cursor) -> dict | None:
    rows = cursor.fetchall()
    if len(rows) != 1:
        if len(rows) > 1:
            st.warning("Multiple possible paired records were found; the operation was blocked for safety.")
        return None
    return dict(zip([column[0] for column in cursor.description], rows[0]))


def find_transaction_pair(cursor, row: dict) -> dict | None:
    """Find a counterpart using pre-edit values; supports legacy paired rows."""
    transaction_type = row["transaction_type"]
    amount = abs(float(row["amount"]))
    if row.get("transfer_group_id"):
        cursor.execute(
            """
            SELECT transaction_id, date, account_name, transaction_type, amount,
                   fund_category, source_notes, transfer_to_account, fund_transfer,
                   transfer_group_id
            FROM transactions
            WHERE transfer_group_id = %s AND transaction_id <> %s
            ORDER BY transaction_id LIMIT 2
            """,
            (row["transfer_group_id"], row["transaction_id"]),
        )
    elif transaction_type == "Transfer Out":
        cursor.execute(
            """
            SELECT transaction_id, date, account_name, transaction_type, amount,
                   fund_category, source_notes, transfer_to_account, fund_transfer
            FROM transactions
            WHERE transaction_type = 'Transfer In' AND date = %s
              AND account_name = %s AND ABS(amount) = %s
              AND fund_category IS NOT DISTINCT FROM %s
            ORDER BY transaction_id LIMIT 2
            """,
            (row["date"], row["transfer_to_account"], amount, row["fund_category"]),
        )
    elif transaction_type == "Transfer In":
        cursor.execute(
            """
            SELECT transaction_id, date, account_name, transaction_type, amount,
                   fund_category, source_notes, transfer_to_account, fund_transfer
            FROM transactions
            WHERE transaction_type = 'Transfer Out' AND date = %s
              AND transfer_to_account = %s AND ABS(amount) = %s
              AND fund_category IS NOT DISTINCT FROM %s
            ORDER BY transaction_id LIMIT 2
            """,
            (row["date"], row["account_name"], amount, row["fund_category"]),
        )
    elif row.get("fund_transfer") or str(row.get("source_notes") or "").lower().startswith("fund transfer"):
        opposite = "Deposit" if transaction_type == "Withdrawal" else "Withdrawal"
        cursor.execute(
            """
            SELECT transaction_id, date, account_name, transaction_type, amount,
                   fund_category, source_notes, transfer_to_account, fund_transfer
            FROM transactions
            WHERE date = %s AND account_name = %s AND ABS(amount) = %s
              AND transaction_type = %s
              AND fund_category IS DISTINCT FROM %s
            ORDER BY transaction_id LIMIT 2
            """,
            (row["date"], row["account_name"], amount, opposite, row["fund_category"]),
        )
    else:
        return None
    return _unique_row_from_cursor(cursor)


def fetch_transaction_pair_for_display(transaction_id: int) -> dict | None:
    """Return the paired transaction for the editor's read-only preview."""
    conn = get_db_connection()
    if not conn:
        return None
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT * FROM transactions WHERE transaction_id = %s", (transaction_id,))
        row = _row_from_cursor(cursor)
        return find_transaction_pair(cursor, row) if row is not None else None
    except psycopg2.Error as exc:
        st.error(f"Could not retrieve the paired transaction: {exc}")
        return None
    finally:
        cursor.close()
        conn.close()


def update_transaction(transaction_id: int, values: dict) -> bool:
    conn = get_db_connection()
    if not conn:
        return False
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT * FROM transactions WHERE transaction_id = %s FOR UPDATE", (transaction_id,))
        current = _row_from_cursor(cursor)
        if current is None:
            raise ValueError(f"Transaction #{transaction_id} was not found.")
        _refuse_linked(current)
        pair = find_transaction_pair(cursor, current)
        fund_movement = bool(current.get("fund_transfer")) or str(current.get("source_notes") or "").lower().startswith("fund transfer")
        paired = current["transaction_type"] in ("Transfer Out", "Transfer In") or fund_movement
        if paired and pair is None:
            raise ValueError("The paired transaction could not be found; update cancelled.")
        transfer_group_id = current.get("transfer_group_id") or (str(uuid.uuid4()) if paired else None)

        amount = abs(float(values["amount"]))
        signed_amount = -amount if current["transaction_type"] in ("Transfer Out", "Withdrawal") else amount
        cursor.execute(
            """
            UPDATE transactions
            SET date = %s, account_name = %s, amount = %s,
                fund_category = %s, source_notes = %s,
                    transfer_to_account = %s, fund_transfer = %s,
                    transfer_group_id = %s
            WHERE transaction_id = %s
            """,
            (values["date"], values["account_name"], signed_amount, values["fund_category"],
             values.get("source_notes") or None, values.get("transfer_to_account"),
             fund_movement, transfer_group_id, transaction_id),
        )

        if pair is not None:
            if current["transaction_type"] in ("Transfer Out", "Transfer In"):
                if current["transaction_type"] == "Transfer Out":
                    pair_values = (values["date"], values["transfer_to_account"], "Transfer In", amount,
                                   values["fund_category"], pair.get("source_notes"), None, False)
                else:
                    pair_values = (values["date"], pair["account_name"], "Transfer Out", -amount,
                                   values["fund_category"], pair.get("source_notes"), values["account_name"], False)
            else:
                pair_values = (values["date"], values["account_name"],
                               "Deposit" if current["transaction_type"] == "Withdrawal" else "Withdrawal",
                               amount if current["transaction_type"] == "Withdrawal" else -amount,
                               pair["fund_category"], pair.get("source_notes"), None, True)
            cursor.execute(
                """
                UPDATE transactions
                SET date = %s, account_name = %s, transaction_type = %s,
                    amount = %s, fund_category = %s, source_notes = %s,
                    transfer_to_account = %s, fund_transfer = %s,
                    transfer_group_id = %s
                WHERE transaction_id = %s
                """,
                (*pair_values, transfer_group_id, pair["transaction_id"]),
            )
        conn.commit()
        return True
    except (psycopg2.Error, ValueError) as exc:
        conn.rollback()
        st.error(f"Transaction update failed: {exc}")
        return False
    finally:
        cursor.close()
        conn.close()


def delete_transaction(transaction_id: int) -> bool:
    """Delete a transaction and its paired counterpart atomically."""
    conn = get_db_connection()
    if not conn:
        return False
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT * FROM transactions WHERE transaction_id = %s FOR UPDATE", (transaction_id,))
        row = _row_from_cursor(cursor)
        if row is None:
            raise ValueError(f"Transaction #{transaction_id} was not found.")
        _refuse_linked(row)
        pair = find_transaction_pair(cursor, row)
        paired = row["transaction_type"] in ("Transfer Out", "Transfer In") or bool(row.get("fund_transfer")) or str(row.get("source_notes") or "").lower().startswith("fund transfer")
        if paired and pair is None:
            raise ValueError("The paired transaction could not be found; deletion cancelled.")
        if pair is not None:
            cursor.execute("DELETE FROM transactions WHERE transaction_id = %s", (pair["transaction_id"],))
        cursor.execute("DELETE FROM transactions WHERE transaction_id = %s", (transaction_id,))
        conn.commit()
        return True
    except (psycopg2.Error, ValueError) as exc:
        conn.rollback()
        st.error(f"Transaction deletion failed: {exc}")
        return False
    finally:
        cursor.close()
        conn.close()
