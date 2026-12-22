import streamlit as st  # type: ignore
from utils.connection import get_db_connection  # type: ignore
import psycopg2  # type: ignore
import pandas as pd  # type: ignore

from utils.money_rules import regular_spending_sql


def find_matching_expense(expense_data: dict) -> pd.DataFrame:
    """
    Exact duplicate check for statement ingestion.
    source_notes is included so a user can intentionally distinguish a same-day,
    same-source, same-item, same-amount purchase by adding a note.
    """
    conn = get_db_connection()
    if not conn:
        return pd.DataFrame()
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT id, date, items, amount, category, payment_method, source_notes
            FROM expense
            WHERE date = %s
              AND payment_method IS NOT DISTINCT FROM %s
              AND amount = %s
              AND lower(trim(items)) = lower(trim(%s))
              AND COALESCE(trim(source_notes), '') = COALESCE(trim(%s), '')
            ORDER BY id DESC
            """,
            (
                expense_data.get("date"),
                expense_data.get("payment_method"),
                expense_data.get("amount"),
                expense_data.get("items"),
                expense_data.get("source_notes"),
            ),
        )
        rows = cursor.fetchall()
        cols = [col[0] for col in cursor.description]
        return pd.DataFrame(rows, columns=cols)
    except psycopg2.Error as e:
        st.error(f"Error checking duplicate expense data: {e}")
        return pd.DataFrame()
    finally:
        cursor.close()
        conn.close()


def find_manual_duplicate_expense(expense_data: dict) -> pd.DataFrame:
    """
    Manual entry duplicate check.
    Item name and source_notes are intentionally ignored because manual entries
    can use different labels for the same real-world purchase.
    """
    conn = get_db_connection()
    if not conn:
        return pd.DataFrame()
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT id, date, items, amount, category, payment_method, source_notes
            FROM expense
            WHERE date = %s
              AND category = %s
              AND amount = %s
              AND payment_method IS NOT DISTINCT FROM %s
            ORDER BY id DESC
            """,
            (
                expense_data.get("date"),
                expense_data.get("category"),
                expense_data.get("amount"),
                expense_data.get("payment_method"),
            ),
        )
        rows = cursor.fetchall()
        cols = [col[0] for col in cursor.description]
        return pd.DataFrame(rows, columns=cols)
    except psycopg2.Error as e:
        st.error(f"Error checking manual duplicate expense data: {e}")
        return pd.DataFrame()
    finally:
        cursor.close()
        conn.close()


def insert_expense_data(validated_data: dict):
    conn = get_db_connection()
    if conn:
        cursor = conn.cursor()
        try:
            query = """
                INSERT INTO expense (
                    date, items, amount, category,
                    traveling_category, trip, payment_method, source_notes,
                    house_category,
                    exclude_from_monthly,
                    target_fund_category,
                    split_fund_category_1,
                    split_amount_1,
                    injection_source
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """
            values = (
                validated_data["date"],
                validated_data["items"],
                validated_data["amount"],
                validated_data["category"],
                validated_data.get("traveling_category"),
                validated_data.get("trip"),
                validated_data.get("payment_method"),
                validated_data.get("source_notes"),
                validated_data.get("house_category"),
                validated_data.get("exclude_from_monthly", False),
                validated_data.get("target_fund_category"),
                validated_data.get("split_fund_category_1"),
                validated_data.get("split_amount_1") or 0.0,
                validated_data.get("injection_source"),
            )
            cursor.execute(query, values)
            conn.commit()
            st.success("Transaction recorded successfully!")
            return True

        except psycopg2.Error as e:
            conn.rollback()
            st.error(f"Error inserting expense data: {e}")
            return False
        finally:
            cursor.close()
            conn.close()
    else:
        st.info("Database connection failed, cannot insert data.")
        return False


def fetch_monthly_regular_expenses(year, month):
    """Non-housing regular spending of one month (Monthly Saving Calculation).

    Rule from utils/money_rules.py: no fund-withdrawal expense, no house row,
    never Traveling. Read from the expense table, not the dbt view.
    """
    conn = get_db_connection()
    if not conn:
        st.error("Database connection failed, cannot fetch expense data.")
        return pd.DataFrame()
    query = f"""
        SELECT e.date, e.amount, e.category
        FROM expense e
        WHERE EXTRACT(YEAR FROM e.date) = %s
          AND EXTRACT(MONTH FROM e.date) = %s
          AND {regular_spending_sql('e')};
    """
    try:
        with conn.cursor() as cursor:
            cursor.execute(query, (year, month))
            columns = [desc[0] for desc in cursor.description]
            return pd.DataFrame(cursor.fetchall(), columns=columns)
    except psycopg2.Error as e:
        st.error(f"Error fetching monthly expenses: {e}")
        return pd.DataFrame()
    finally:
        conn.close()


def fetch_recent_expenses(since) -> pd.DataFrame | None:
    """Every expense dated `since` or later, newest first, for the Recent
    expenses list on Expense Input. Fund-paid rows are included so you can see
    what is recorded; house rows are left out (they are on House Expenses).
    None when the database cannot be read.
    """
    conn = get_db_connection()
    if not conn:
        return None
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT date, items, amount, category, payment_method,
                       exclude_from_monthly, source_notes, injection_source
                FROM expense
                WHERE category != 'House'
                  AND house_category IS NULL
                  AND date >= %s
                ORDER BY date DESC, id DESC
                """,
                (since,),
            )
            columns = [desc[0] for desc in cursor.description]
            return pd.DataFrame(cursor.fetchall(), columns=columns)
    except psycopg2.Error as e:
        st.error(f"Error reading recent expenses: {e}")
        return None
    finally:
        conn.close()


def fetch_house_expesne():
    conn = get_db_connection()
    if conn:
        try:
            cursor = conn.cursor()
            # House expenses come from the raw expense table, not the dbt view
            # because the dbt view filters out House category
            query = """
                SELECT id, date, items, amount, category, house_category,
                    COALESCE(trim(source_notes), '') = 'House_Sheet' AS from_sheet,
                    CASE
                        WHEN house_category = 'Mortgage' THEN 'Mortgage'
                        WHEN house_category = 'Extra Mortgage' THEN 'Extra Mortgage'
                        WHEN house_category IN ('Internet', 'Electricity', 'Insurance',
                             'Water & Sewage', 'Oil', 'Snow Removal') THEN 'Regular Expenses'
                        WHEN house_category LIKE '%Repair%' THEN 'Repairs'
                        WHEN house_category LIKE '%Tax%' THEN 'Tax'
                        ELSE 'Other'
                    END AS house_summary_category,
                    EXTRACT(MONTH FROM date) AS month,
                    EXTRACT(YEAR FROM date)  AS year
                FROM expense
                WHERE category = 'House'
                   OR house_category IS NOT NULL
                ORDER BY date DESC, id DESC
            """
            cursor.execute(query)
            rows = cursor.fetchall()
            cols = [col[0] for col in cursor.description]
            df = pd.DataFrame(rows, columns=cols)
            return df

        except psycopg2.Error as e:
            st.error(f"Error retrieving house expense data: {e}")
            return pd.DataFrame()
        finally:
            cursor.close()
            conn.close()
    else:
        st.info("Database connection failed, cannot retrieve data.")
        return pd.DataFrame()
