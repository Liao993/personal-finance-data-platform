"""Pick-lists (categories, payment methods, ...) read from the database.

Pages call these functions instead of keeping lists and figures in code or .env.
Results are cached for a few minutes; call clear_reference_cache() after a
list is edited so the change shows at once.

`keep` adds one value that may no longer be active (for example the category
of an old record being edited) so the record is not silently changed.
"""
from __future__ import annotations

import datetime
from decimal import Decimal

import psycopg2  # type: ignore
import streamlit as st  # type: ignore

from utils.connection import get_db_connection

CACHE_SECONDS = 300


@st.cache_data(ttl=CACHE_SECONDS, show_spinner=False)
def _fetch_names(query: str) -> tuple[str, ...]:
    """Run a query that returns one text column. Failures raise, so they are
    never cached."""
    conn = get_db_connection()
    if not conn:
        raise RuntimeError("Database connection failed.")
    try:
        cursor = conn.cursor()
        cursor.execute(query)
        return tuple(row[0] for row in cursor.fetchall())
    finally:
        conn.close()


@st.cache_data(ttl=CACHE_SECONDS, show_spinner=False)
def _fetch_rows(query: str) -> tuple[tuple, ...]:
    """Like _fetch_names for several columns."""
    conn = get_db_connection()
    if not conn:
        raise RuntimeError("Database connection failed.")
    try:
        cursor = conn.cursor()
        cursor.execute(query)
        return tuple(tuple(row) for row in cursor.fetchall())
    finally:
        conn.close()


def clear_reference_cache() -> None:
    _fetch_names.clear()
    _fetch_rows.clear()


def _names(query: str, keep: str | None = None) -> list[str]:
    try:
        names = list(_fetch_names(query))
    except (RuntimeError, psycopg2.Error) as error:
        st.error(f"Could not load the list from the database: {error}")
        names = []
    if keep and keep not in names:
        names.append(keep)
    return names


def get_expense_categories(
    include_system: bool = False,
    include_inactive: bool = False,
    keep: str | None = None,
) -> list[str]:
    """Expense categories in display order.

    include_system adds categories written by imports (House); the entry
    forms leave them out. include_inactive adds hidden old values, for filters.
    """
    conditions = []
    if not include_inactive:
        conditions.append("is_active")
    if not include_system:
        conditions.append("NOT is_system")
    where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    return _names(
        f"SELECT name FROM expense_categories {where} ORDER BY lower(name) IN ('other', 'others'), lower(name), name",
        keep,
    )


def get_travel_categories(keep: str | None = None) -> list[str]:
    return _names(
        "SELECT name FROM travel_categories WHERE is_active ORDER BY lower(name) IN ('other', 'others'), lower(name), name",
        keep,
    )


def get_payment_methods(
    include_inactive: bool = False, keep: str | None = None
) -> list[str]:
    where = "" if include_inactive else "WHERE is_active"
    return _names(
        f"SELECT name FROM payment_methods {where} ORDER BY lower(name) IN ('other', 'others'), lower(name), name",
        keep,
    )


def get_income_sources(keep: str | None = None) -> list[str]:
    """Visible income sources (Admin > Categories & accounts), A to Z, Other last."""
    return _names(
        "SELECT name FROM income_sources WHERE is_active ORDER BY lower(name) IN ('other', 'others'), lower(name), name",
        keep,
    )


def get_income_payers(keep: str | None = None) -> list[str]:
    """Visible income payers (Admin > Categories & accounts > Income payers), A to Z."""
    return _names(
        "SELECT name FROM income_payers WHERE is_active ORDER BY lower(name) IN ('other', 'others'), lower(name), name",
        keep,
    )


def get_income_color_names(by: str) -> list[str]:
    """Every income source or payer (hidden ones too) in the order they were
    added, for fixed chart colours on Historical. `by` = "source" or "payer"."""
    table = {"source": "income_sources", "payer": "income_payers"}[by]
    return _names(f"SELECT name FROM {table} ORDER BY id")


def get_investment_sources() -> tuple[str, ...]:
    """Income sources ticked 'Investment' (hidden ones too: old rows keep them)."""
    return tuple(_names("SELECT name FROM income_sources WHERE is_investment ORDER BY name"))


def index_of(options: list[str], value: str | None, default: int = 0) -> int:
    """Position of value in options, or default when it is not there."""
    try:
        return options.index(value)
    except ValueError:
        return default


def get_accounts(include_inactive: bool = False, keep: str | None = None) -> list[str]:
    where = "" if include_inactive else "WHERE is_active"
    return _names(f"SELECT name FROM accounts {where} ORDER BY lower(name) IN ('other', 'others'), lower(name), name", keep)


def get_fund_categories(
    include_inactive: bool = False, keep: str | None = None
) -> list[str]:
    where = "" if include_inactive else "WHERE is_active"
    return _names(
        f"SELECT name FROM fund_categories {where} ORDER BY lower(name) IN ('other', 'others'), lower(name), name", keep
    )


def get_expense_fund_categories(keep: str | None = None) -> list[str]:
    """Funds offered when an expense is paid from a fund: every active fund
    except the Emergency type (a short month uses the automatic adjustment)."""
    from utils.funds import expense_fund_names, get_fund_settings

    return expense_fund_names(get_fund_categories(keep=keep), get_fund_settings(), keep)


def get_asset_classes(
    include_inactive: bool = False, keep: str | None = None
) -> list[str]:
    """Portfolio asset classes in the owner's order (Admin sort order)."""
    where = "" if include_inactive else "WHERE is_active"
    return _names(
        f"SELECT name FROM asset_classes {where} ORDER BY sort_order, lower(name), name", keep
    )


def _marked_account(column: str) -> str | None:
    names = _names(f"SELECT name FROM accounts WHERE {column} AND is_active")
    return names[0] if names else None


def get_default_spending_account() -> str | None:
    """The account that pays fund-covered expenses and receives income, or None."""
    return _marked_account("is_default_spending")


def get_summary_accounts() -> list[tuple[str, str]]:
    """(account name, label) for the Current Saving summary, in display order.

    Accounts with show_in_summary = FALSE are left out; the label is the
    account's display_name when it has one.
    """
    try:
        rows = _fetch_rows(
            "SELECT name, coalesce(nullif(btrim(display_name), ''), name) "
            "FROM accounts WHERE is_active AND show_in_summary "
            "ORDER BY lower(name) IN ('other', 'others'), lower(name), name"
        )
    except (RuntimeError, psycopg2.Error) as error:
        st.error(f"Could not load the list from the database: {error}")
        return []
    return [(name, label) for name, label in rows]


NOT_COMMON_STORE = "Not Common Store"


def get_common_stores() -> list[str]:
    """Store names for the expense forms, after the 'Not Common Store' choice."""
    return [NOT_COMMON_STORE] + _names(
        "SELECT name FROM common_stores WHERE is_active ORDER BY lower(name) IN ('other', 'others'), lower(name), name"
    )


def get_merchant_category_rules() -> dict[str, str]:
    """Statement keyword -> expense category, in matching order: the longest
    (most specific) keyword first, so 'SUPERSTORE GAS' wins over 'SUPERSTORE'."""
    try:
        rows = _fetch_rows(
            "SELECT keyword, category FROM merchant_rules "
            "WHERE is_active AND rule_type = 'category' ORDER BY length(keyword) DESC, keyword"
        )
    except (RuntimeError, psycopg2.Error) as error:
        st.error(f"Could not load the list from the database: {error}")
        return {}
    return {keyword: category for keyword, category in rows}


def get_merchant_keywords(rule_type: str) -> list[str]:
    """Keywords of one rule type: 'hotel', 'not_travel' or 'home_region'."""
    if rule_type not in ("hotel", "not_travel", "home_region"):
        raise ValueError(f"Unknown rule type: {rule_type}")
    return _names(
        "SELECT keyword FROM merchant_rules "
        f"WHERE is_active AND rule_type = '{rule_type}' ORDER BY keyword"
    )


# --- Personal settings (app_settings, mortgage_yearly) ----------------------

def _rows(query: str) -> tuple[tuple, ...]:
    try:
        return _fetch_rows(query)
    except (RuntimeError, psycopg2.Error) as error:
        st.error(f"Could not load the settings from the database: {error}")
        return ()


def get_setting_amount(key: str) -> Decimal:
    """A money setting (biweekly_income, mortgage_total, mortgage_left); 0 if unset."""
    for row_key, amount, _ in _rows("SELECT key, amount, date_value FROM app_settings"):
        if row_key == key:
            return Decimal(amount) if amount is not None else Decimal("0")
    return Decimal("0")


def get_mortgage_history() -> dict[int, dict[str, Decimal]]:
    """Principal and interest paid per finished year, oldest first."""
    rows = _rows(
        "SELECT year, principal, interest FROM mortgage_yearly "
        "WHERE principal <> 0 OR interest <> 0 ORDER BY year"
    )
    return {
        int(year): {"principal": Decimal(principal), "interest": Decimal(interest)}
        for year, principal, interest in rows
    }


def get_years() -> list[int]:
    """Years to choose from: the first year with data up to next year."""
    this_year = datetime.date.today().year
    try:
        first = _fetch_names(
            "SELECT MIN(EXTRACT(YEAR FROM date))::int FROM ("
            "SELECT date FROM expense UNION ALL SELECT date FROM income "
            "UNION ALL SELECT date FROM transactions) AS dated"
        )[0]
    except (RuntimeError, psycopg2.Error, IndexError) as error:
        st.error(f"Could not load the years from the database: {error}")
        first = None
    first = min(int(first), this_year) if first else this_year
    return list(range(first, this_year + 2))
