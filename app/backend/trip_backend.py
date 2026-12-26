import streamlit as st # type: ignore
from utils.connection import get_db_connection # type: ignore
import psycopg2 # type: ignore
import pandas as pd # type: ignore
from utils.marts import read_mart
from utils.trip_names import sort_trips_latest_first
def _query(sql, params=()):
    """Run a read query; a DataFrame, empty on error or no connection."""
    conn = get_db_connection()
    if not conn:
        return pd.DataFrame()
    cursor = conn.cursor()
    try:
        cursor.execute(sql, params)
        cols = [col[0] for col in cursor.description]
        return pd.DataFrame(cursor.fetchall(), columns=cols)
    except psycopg2.Error as e:
        st.error(f"Error retrieving trip data: {e}")
        return pd.DataFrame()
    finally:
        cursor.close()
        conn.close()


def fetch_trip_list():
    """Every trip with its first and last day, latest trip first
    (dbt mart_travel_trips)."""
    df = read_mart("""
        SELECT trip, first_day, last_day FROM {schema}.mart_travel_trips
        ORDER BY last_day DESC, trip
    """)
    return pd.DataFrame() if df is None else df


def fetch_trip_rows(trip):
    """Every expense of one trip with its me / others split
    (dbt mart_travel_trip_expenses: Trip fund or no withdrawal = me, another
    fund = others)."""
    df = read_mart("""
        SELECT expense_id AS id, expense_date AS date, items, amount,
               travel_category AS traveling_category, paid_by_me, paid_by_others,
               paid_from_fund AS target_fund_category,
               split_fund AS split_fund_category_1, split_amount AS split_amount_1,
               payment_method, source_notes, trip
        FROM {schema}.mart_travel_trip_expenses
        WHERE trip = %s
        ORDER BY expense_date, expense_id
    """, (trip,))
    if df is None:
        return pd.DataFrame()
    for col in ("amount", "paid_by_others", "paid_by_me", "split_amount_1"):
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0).astype(float)
    return df


def fetch_all_trips():
    """Every trip name, latest first by the month in its name (Place-MMYYYY);
    used wherever a trip is picked: Expense Input, Admin and Upload."""
    df = _query("""
        SELECT trip, MAX(date) AS last_day FROM expense
        WHERE trip IS NOT NULL AND btrim(trip) <> ''
          AND upper(btrim(trip)) NOT IN ('NONE', 'NULL')
        GROUP BY trip
    """)
    if df.empty:
        return []
    return sort_trips_latest_first(df["trip"].tolist(), dict(zip(df["trip"], df["last_day"])))


def fetch_trip_insights():
    """Every expense of every trip, with the trip's month, estimated days and
    when it was paid (dbt mart_travel_insights), for the Compare trips tab."""
    df = read_mart("""
        SELECT expense_id, trip, trip_month, trip_start, trip_end, trip_days,
               expense_date, items, travel_category, paid_when, amount, paid_by_me
        FROM {schema}.mart_travel_insights
        ORDER BY expense_date, expense_id
    """)
    if df is None:
        return pd.DataFrame()
    for col in ("amount", "paid_by_me"):
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0).astype(float)
    return df
