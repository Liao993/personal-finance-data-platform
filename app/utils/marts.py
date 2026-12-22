"""Read the dbt marts (report views in the DBT_SCHEMA schema).

Report pages read only marts: the money rules live once, in SQL, in
dbt/budget_project/models (MONEY_RULES.md is the spec). Write a query with
``{schema}`` where the schema goes, e.g.
``read_mart("SELECT * FROM {schema}.mart_travel_trips")``.
"""
from __future__ import annotations

import os
import re

import pandas as pd  # type: ignore
import psycopg2  # type: ignore
import streamlit as st  # type: ignore

from utils.connection import get_db_connection  # type: ignore

MISSING_MESSAGE = (
    "Analytics views are not built yet. Run ./dev.sh dbt (or ./prod.sh dbt)."
)


def dbt_schema() -> str:
    """The schema dbt builds its views in (DBT_SCHEMA, default dbt_budget)."""
    schema = os.getenv("DBT_SCHEMA") or "dbt_budget"
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", schema):
        raise ValueError(f"DBT_SCHEMA is not a plain schema name: {schema!r}")
    return schema


def mart_sql(sql: str) -> str:
    """The query with {schema} filled in (quoted)."""
    return sql.replace("{schema}", f'"{dbt_schema()}"')


def read_mart(sql: str, params=None) -> pd.DataFrame | None:
    """Run a read query on the marts. None when it can't be read (with a
    message on the page: views missing, or no database)."""
    conn = get_db_connection()
    if not conn:
        st.info("Database connection failed, cannot retrieve data.")
        return None
    try:
        with conn.cursor() as cur:
            cur.execute(mart_sql(sql), params)
            cols = [c[0] for c in cur.description]
            return pd.DataFrame(cur.fetchall(), columns=cols)
    except psycopg2.errors.UndefinedTable:
        st.error(MISSING_MESSAGE)
        return None
    except psycopg2.Error as e:
        st.error(f"Error reading the report views: {e}")
        return None
    finally:
        conn.close()
