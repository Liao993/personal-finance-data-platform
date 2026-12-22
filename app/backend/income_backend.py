import streamlit as st # type: ignore
from utils.connection import get_db_connection # type: ignore
import psycopg2 # type: ignore
import pandas as pd # type: ignore
from backend.account_backend import get_default_spending_account


def _income_schema_columns(cursor) -> set[str]:
    """Return optional income schema columns present in this database."""
    cursor.execute(
        """
        SELECT column_name
        FROM information_schema.columns
        WHERE table_schema = 'public'
          AND table_name = 'income'
          AND column_name IN ('deposit_account', 'exclude_from_monthly', 'fund_category', 'payer')
        """
    )
    return {row[0] for row in cursor.fetchall()}


# ---------------------------------------------------------------------------
# Insert income + optional linked deposit transaction
# ---------------------------------------------------------------------------

def insert_income_data(validated_data: dict):
    conn = get_db_connection()
    if not conn:
        st.info("Database connection failed, cannot insert data.")
        return False

    try:
        cursor = conn.cursor()
        deposit_account = (
            validated_data.get("deposit_account") or get_default_spending_account(cursor)
        )
        optional_columns = _income_schema_columns(cursor)
        has_deposit_account = "deposit_account" in optional_columns
        has_exclude_from_monthly = "exclude_from_monthly" in optional_columns
        has_fund_category = "fund_category" in optional_columns

        # 1. Insert income row and return the new id
        columns = ["date", "amount", "source", "regular", "notes"]
        values = [
            validated_data["date"], validated_data["amount"],
            validated_data["source"], validated_data["regular"],
            validated_data["notes"],
        ]
        if has_deposit_account:
            columns.append("deposit_account")
            values.append(deposit_account)
        if has_exclude_from_monthly:
            columns.append("exclude_from_monthly")
            values.append(validated_data.get("exclude_from_monthly", False))
        if has_fund_category:
            columns.append("fund_category")
            values.append(validated_data.get("fund_category"))
        payer = validated_data.get("payer") or None
        if "payer" in optional_columns:
            columns.append("payer")
            values.append(payer)
            if payer and validated_data.get("payer_is_new"):
                # A new payer joins the list.
                cursor.execute(
                    "INSERT INTO income_payers (name) VALUES (%s) ON CONFLICT (name) DO NOTHING",
                    (payer,),
                )
        placeholders = ", ".join(["%s"] * len(values))
        query = f"""
            INSERT INTO income ({', '.join(columns)})
            VALUES ({placeholders})
            RETURNING id
        """
        cursor.execute(query, values)
        new_income_id = cursor.fetchone()[0]

        # The database trigger creates/synchronizes the linked transaction.

        conn.commit()
        if payer and validated_data.get("payer_is_new"):
            from utils.reference_data import clear_reference_cache
            clear_reference_cache()
        return True

    except ValueError as e:
        conn.rollback()
        st.error(str(e))
        return False
    except psycopg2.Error as e:
        conn.rollback()
        st.error(f"Error inserting income data: {e}")
        return False
    finally:
        cursor.close()
        conn.close()


# ---------------------------------------------------------------------------
# Fetch helpers
# ---------------------------------------------------------------------------

def fetch_monthly_income(year, month):
    conn = get_db_connection()
    if conn:
        cursor = conn.cursor()
        try:
            income_columns = _income_schema_columns(cursor)
            if "exclude_from_monthly" in income_columns:
                account_filter = "AND exclude_from_monthly = FALSE"
            elif "deposit_account" in income_columns:
                account_filter = "AND deposit_account ILIKE '%%chequing%%'"
            else:
                account_filter = ""
            query = f"""
                SELECT SUM(amount)
                FROM income
                WHERE EXTRACT(YEAR FROM date) = %s
                  AND EXTRACT(MONTH FROM date) = %s
                  {account_filter};
            """
            cursor.execute(query, (year, month))
            result = cursor.fetchone()
            if result and result[0] is not None:
                return float(result[0])
            else:
                return 0.0

        except psycopg2.Error as e:
            st.error(f"Error retrieving income data: {e}")
            return []
        finally:
            cursor.close()
            conn.close()
    else:
        st.info("Database connection failed, cannot retrieve data.")
        return []

def fetch_last_income_data():
    """Fetches the last 20 income records across current and legacy schemas."""
    conn = get_db_connection()
    if conn:
        try:
            cursor = conn.cursor()
            optional_columns = _income_schema_columns(cursor)
            has_deposit_account = "deposit_account" in optional_columns
            deposit_column = "deposit_account" if has_deposit_account else "NULL::varchar AS deposit_account"
            payer_column = "payer" if "payer" in optional_columns else "NULL::varchar AS payer"
            query = f"""
                SELECT date, amount, source, {payer_column}, notes, {deposit_column}
                FROM income
                ORDER BY date DESC
                LIMIT 20;
            """
            cursor.execute(query)
            rows = cursor.fetchall()
            cols = [col[0] for col in cursor.description]
            df = pd.DataFrame(rows, columns=cols)
            return df

        except psycopg2.Error as e:
            st.error(f"Error retrieving last income data: {e}")
            return pd.DataFrame()
        finally:
            cursor.close()
            conn.close()
