"""Read the totals behind the homepage cash-flow chart from the dbt marts
mart_home_cash_flow_monthly and mart_home_moves.

Uses the same rules as the rest of the app:
- Income with exclude_from_monthly = FALSE is monthly income, whatever its
  source; it counts in the monthly saving (as Monthly Saving Calculation does).
  Income marked exclude_from_monthly is one-time: "Investment" when its source
  is ticked "Investment" in Admin > Categories & accounts > Income sources.
- Deposits that are not income (gifts, family support, ...) and other income
  marked exclude_from_monthly are "other money (not monthly)".
- Regular spending = housing + non-housing (rules in utils/money_rules.py).
  Housing is the monthly "saved from" transfer into the house fund; it is
  spending here, not saving, and the house fund's own rows (its withdrawals,
  the Google Sheet detail) stay on the House Expenses page. Non-housing is
  every expense that counts in the monthly saving (no fund withdrawals, no
  house rows, never Traveling), read from the expense table.
- Plain deposits (Transactions > Deposit / Withdrawal: money that is not
  mine, e.g. a damage deposit or a loan) come in as "Other money"; plain
  withdrawals (giving it back) are not spending, so they are skipped.
- Fund rows come from the transactions table. Amounts are compared with ABS()
  because older rows store withdrawals as positive numbers.
Portfolio holdings are not read: they are tracked by hand, apart from the
transactions.
"""
from __future__ import annotations

import datetime as dt
from decimal import Decimal

import psycopg2  # type: ignore
import streamlit as st  # type: ignore

from modules.cash_flow.flows import CashFlowTotals, deposit_group
from utils.connection import get_db_connection  # type: ignore
from utils.funds import get_funds
from utils.marts import read_mart
from utils.money_rules import HOUSING, NON_HOUSING
NO_FUND = "(no fund)"

# The period's totals per kind and keys (dbt mart_home_cash_flow_monthly).
_TOTALS = """
    SELECT kind, source, is_excluded, fund, fund_kind, SUM(amount) AS amount
    FROM {schema}.mart_home_cash_flow_monthly
    WHERE month >= %(start)s AND month < %(end)s
    GROUP BY 1, 2, 3, 4, 5
"""

# Fund and account moves of the period (dbt mart_home_moves).
_MOVES = """
    SELECT move_type, from_name, to_name, amount
    FROM {schema}.mart_home_moves
    WHERE move_date >= %(start)s AND move_date < %(end)s
    ORDER BY move_date, transaction_id
"""

_YEARS = """
    SELECT DISTINCT year FROM {schema}.fct_money_movements
    WHERE year IS NOT NULL ORDER BY 1 DESC
"""


def _dec(value) -> Decimal:
    return Decimal(str(value)) if value is not None else Decimal("0")


def fetch_years() -> list[int]:
    df = read_mart(_YEARS)
    return [] if df is None else [int(y) for y in df["year"]]


def _investment_sources() -> set[str]:
    conn = get_db_connection()
    if not conn:
        return set()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT name FROM income_sources WHERE is_investment")
            return {row[0] for row in cur.fetchall()}
    except psycopg2.Error as e:
        st.error(f"Error reading income sources: {e}")
        return set()
    finally:
        conn.close()


def fetch_cash_flow(start: dt.date, end: dt.date):
    """Totals for start <= date < end (whole months).

    Returns (CashFlowTotals, fund_moves, account_moves), or None when the
    report views cannot be read.
    """
    params = {"start": start, "end": end}
    rows = read_mart(_TOTALS, params)
    moves = read_mart(_MOVES, params)
    if rows is None or moves is None:
        return None
    rows = rows.astype(object).where(rows.notna(), None)
    totals = CashFlowTotals()
    investment = _investment_sources()

    for r in rows[rows["kind"] == "income"].itertuples():
        excluded = bool(r.is_excluded)
        bucket = totals.excluded_income if excluded else totals.counted_income
        group = deposit_group(r.source, excluded, investment)
        bucket[group] = bucket.get(group, Decimal("0")) + _dec(r.amount)

    for r in rows[rows["kind"] == "direct_income"].itertuples():
        key = (deposit_group(r.source, True, investment), r.fund or NO_FUND)
        by_group = totals.direct_income_by_group_fund
        by_group[key] = by_group.get(key, Decimal("0")) + _dec(r.amount)

    totals.regular_spending = {
        NON_HOUSING: sum((_dec(a) for a in rows[rows["kind"] == "non_housing"]["amount"]),
                         Decimal("0"))}

    buckets = {
        "saved": totals.saved_by_fund,
        "direct_income": totals.direct_income_by_fund,
        "other_deposit": totals.other_deposits_by_fund,
        "withdrawal": totals.withdrawals_by_fund,
    }
    funds = get_funds()
    house = funds.house
    spent_into = set(funds.spent_into)
    fund_rows = rows[rows["kind"] == "fund_row"]
    per_fund: dict[tuple[str, str], Decimal] = {}
    for r in fund_rows.itertuples():
        key = (r.fund or NO_FUND, r.fund_kind)
        per_fund[key] = per_fund.get(key, Decimal("0")) + _dec(r.amount)
    for (fund, kind), amount in per_fund.items():
        if fund == house and kind == "saved":
            # The monthly house transfer is housing spending.
            totals.regular_spending[HOUSING] = amount
        elif fund in spent_into and kind == "withdrawal":
            # Paid from the house account (detail on House Expenses) or
            # from Loans out: already spent when the money moved in.
            continue
        elif fund == funds.loans:
            # Repayments into Loans out (money owed to me) are not income.
            continue
        elif kind == "repaid":
            # Money that was not mine, given back: not spending (MONEY_RULES.md).
            continue
        else:
            buckets[kind][fund] = amount

    fund_moves = [
        (src or NO_FUND, dst or NO_FUND, _dec(amount))
        for kind, src, dst, amount in moves.itertuples(index=False, name=None)
        if kind == "fund"
    ]
    # Money moved into the house fund or Loans out is spending paid
    # from savings (same rule as Historical Stats): it leaves the source
    # fund. A move back out (a loan repaid) undoes it.
    spent = totals.withdrawals_by_fund
    for src, dst, amount in fund_moves:
        if dst in spent_into and src not in spent_into:
            spent[src] = spent.get(src, Decimal("0")) + abs(amount)
        elif src in spent_into and dst not in spent_into:
            spent[dst] = spent.get(dst, Decimal("0")) - abs(amount)
    for fund in [f for f, v in spent.items() if v <= 0]:
        del spent[fund]  # moved back more than spent this period

    account_moves = [
        (src, dst, _dec(amount))
        for kind, src, dst, amount in moves.itertuples(index=False, name=None)
        if kind == "account"
    ]
    return totals, fund_moves, account_moves
