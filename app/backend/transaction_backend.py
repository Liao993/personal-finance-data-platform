import streamlit as st  # type: ignore
from utils.connection import get_db_connection  # type: ignore
import psycopg2  # type: ignore
import pandas as pd  # type: ignore


def _ensure_fund_transfer_column(cursor):
    """Keep an already-running dev database compatible with this release."""
    cursor.execute(
        """
        ALTER TABLE transactions
        ADD COLUMN IF NOT EXISTS fund_transfer BOOLEAN NOT NULL DEFAULT FALSE
        """
    )


def _transaction_insert_query():
    return """
        INSERT INTO transactions (
            date, account_name, transaction_type, amount,
            fund_category, source_notes, transfer_to_account, fund_transfer,
            transfer_group_id, others_money
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
    """


def _transaction_values(validated_data: dict):
    return (
        validated_data["date"],
        validated_data["account_name"],
        validated_data["transaction_type"],
        validated_data["amount"],
        validated_data["fund_category"],
        validated_data["source_notes"],
        validated_data["transfer_to_account"],
        validated_data.get("fund_transfer", False),
        validated_data.get("transfer_group_id"),
        bool(validated_data.get("others_money", False)),
    )


def insert_transaction_data(validated_data: dict):
    conn = get_db_connection()
    if conn:
        cursor = conn.cursor()
        success = False
        try:
            _ensure_fund_transfer_column(cursor)
            cursor.execute(_transaction_insert_query(), _transaction_values(validated_data))
            conn.commit()
            success = True
        except psycopg2.Error as e:
            conn.rollback()
            st.error(f"Error inserting transaction data: {e}")
        finally:
            cursor.close()
            conn.close()
        return success
    else:
        st.info("Database connection failed, cannot insert data.")
        return False


def insert_transactions_data(validated_data_list: list[dict]):
    """Insert a transfer pair atomically so it cannot be half-recorded."""
    conn = get_db_connection()
    if not conn:
        st.info("Database connection failed, cannot insert data.")
        return False

    cursor = conn.cursor()
    try:
        _ensure_fund_transfer_column(cursor)
        cursor.executemany(
            _transaction_insert_query(),
            [_transaction_values(data) for data in validated_data_list],
        )
        conn.commit()
        return True
    except psycopg2.Error as e:
        conn.rollback()
        st.error(f"Error inserting transaction data: {e}")
        return False
    finally:
        cursor.close()
        conn.close()


def fetch_transaction_deposit_check(year, month):
    """
    Checks if saving deposits already exist for a given month.
    Used by Monthly Calculation to decide Save vs Rerun.
    """
    conn = get_db_connection()
    search_pattern = "saved from%"
    if conn:
        cursor = conn.cursor()
        query = """
            SELECT transaction_id, date, fund_category, amount
            FROM transactions
            WHERE EXTRACT(YEAR FROM date)  = %s
              AND EXTRACT(MONTH FROM date) = %s
              AND transaction_type = 'Deposit'
              AND source_notes LIKE %s
              AND expense_id IS NULL;
        """
        try:
            cursor.execute(query, (year, month, search_pattern))
            columns = [desc[0] for desc in cursor.description]
            df = pd.DataFrame(cursor.fetchall(), columns=columns)
            return df
        except psycopg2.Error as e:
            st.error(f"Error retrieving transaction data: {e}")
            return pd.DataFrame()
        finally:
            cursor.close()
            conn.close()
    else:
        st.info("Database connection failed, cannot retrieve data.")
        return pd.DataFrame()


def fetch_all_transaction_data():
    """
    Fetches all manually recorded transactions (not expense-linked).
    Used by Current Saving Status pivot table (Page 10).
    Expense-linked withdrawals are shown separately on that page.
    """
    conn = get_db_connection()
    columns = []
    if conn:
        cursor = conn.cursor()
        query = """
            SELECT *
            FROM transactions
            WHERE expense_id IS NULL
        """
        try:
            cursor.execute(query)
            columns = [desc[0] for desc in cursor.description]
            data = cursor.fetchall()
            if data:
                return columns, pd.DataFrame(data, columns=columns)
            else:
                return columns, pd.DataFrame(columns=columns)
        except psycopg2.Error as e:
            st.error(f"Error retrieving transaction data: {e}")
            return columns, pd.DataFrame()
        finally:
            cursor.close()
            conn.close()
    else:
        st.info("Database connection failed, cannot retrieve data.")
        return columns, pd.DataFrame()


# Which rows each Transactions page type writes, so "Last transactions" shows
# only that type (Stage 1). Full search and fixes stay in Admin.
LAST_ROWS_FILTERS = {
    "Account Transfer": "transaction_type IN ('Transfer In', 'Transfer Out')",
    "Fund Transfer": "fund_transfer",
    "Deposit / Withdrawal": "others_money",
}
LAST_ROWS_LIMIT = 10


def last_transactions_query(transfer_mode: str | None) -> str:
    """SELECT for the newest rows of one Transactions page type (all rows when
    the type is unknown). The filter is fixed text, never user input."""
    where = LAST_ROWS_FILTERS.get(transfer_mode or "")
    return f"""
        SELECT date, account_name, fund_category, transaction_type, amount,
               source_notes, transaction_id
        FROM transactions
        {"WHERE " + where if where else ""}
        ORDER BY date DESC, transaction_id DESC
        LIMIT {LAST_ROWS_LIMIT};
    """


def fetch_last_transaction_data(transfer_mode: str | None = None):
    conn = get_db_connection()
    if conn:
        cursor = conn.cursor()
        query = last_transactions_query(transfer_mode)
        try:
            cursor.execute(query)
            columns = [desc[0] for desc in cursor.description]
            data = cursor.fetchall()
            if data:
                return pd.DataFrame(data, columns=columns)
            else:
                return pd.DataFrame()
        except psycopg2.Error as e:
            st.error(f"Error retrieving last transaction data: {e}")
            return pd.DataFrame()
        finally:
            cursor.close()
            conn.close()
    else:
        st.info("Database connection failed, cannot retrieve last transaction data.")
        return pd.DataFrame()


def resync_month_saving(month) -> bool:
    """Run the database's resync_month_saving(month): it compares (income -
    regular spending) with the month's "saved from" rows and puts the gap
    through the saving rule. Used after saving a month that spent more than
    it earned: the deposits are all 0, so the database writes the Emergency
    Funds withdrawal "saved from YYYY MM - adjustment" for the shortfall."""
    conn = get_db_connection()
    if not conn:
        st.info("Database connection failed, cannot update the month's saving.")
        return False
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT resync_month_saving(%s)", (month,))
        conn.commit()
        return True
    except psycopg2.Error as e:
        conn.rollback()
        st.error(f"Error writing the emergency adjustment: {e}")
        return False
    finally:
        cursor.close()
        conn.close()


def fetch_last_saved_month() -> str | None:
    """The newest month already split on Monthly Saving, as 'YYYY MM' (from
    the "saved from YYYY MM" deposits), or None when no month is saved yet."""
    conn = get_db_connection()
    if not conn:
        return None
    cursor = conn.cursor()
    try:
        cursor.execute(
            """
            SELECT substring(source_notes FROM 'saved from ([0-9]{4} [0-9]{2})') AS saved_month
            FROM transactions
            WHERE transaction_type = 'Deposit'
              AND expense_id IS NULL
              AND source_notes ~ '^saved from [0-9]{4} [0-9]{2}$'
            ORDER BY saved_month DESC
            LIMIT 1;
            """
        )
        row = cursor.fetchone()
        return row[0] if row else None
    except psycopg2.Error as e:
        st.error(f"Error retrieving the last saved month: {e}")
        return None
    finally:
        cursor.close()
        conn.close()
