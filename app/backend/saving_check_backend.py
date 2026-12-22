"""Read a split month's saving rows, and check every split month adds up.

A month is "split" once Monthly Saving Calculation saved its "saved from
YYYY MM" deposits. After that the database triggers move those deposits by
themselves when the month's regular income or spending changes. These reads
only make that visible; they never change anything.

The rules (which rows count) are the database's own: the check uses
expense_counts_in_monthly_saving(), the same function the triggers use.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

import psycopg2  # type: ignore

from utils.connection import get_db_connection

# Each split month's saving rows, one line per fund. Adjustment withdrawals
# ("saved from YYYY MM - adjustment") are kept apart from the deposits.
SPLIT_ROWS_SQL = """
    SELECT date_trunc('month', date)::date AS month,
           fund_category,
           (transaction_type = 'Withdrawal') AS is_adjustment,
           SUM(ABS(amount)) AS amount
    FROM transactions
    WHERE date_trunc('month', date)::date = ANY(%s)
      AND source_notes LIKE 'saved from%%'
      AND expense_id IS NULL
      AND fund_transfer = FALSE
    GROUP BY 1, 2, 3
"""

# Every split month: income - regular spending against its saving rows.
# Same sums as resync_month_saving() in the database.
MONTH_CHECK_SQL = """
    WITH saved AS (
        SELECT date_trunc('month', date)::date AS month,
               SUM(CASE WHEN transaction_type = 'Deposit' THEN amount
                        ELSE -ABS(amount) END) AS saved
        FROM transactions
        WHERE source_notes LIKE 'saved from%%'
          AND expense_id IS NULL
          AND fund_transfer = FALSE
        GROUP BY 1
    ),
    inc AS (
        SELECT date_trunc('month', date)::date AS month, SUM(amount) AS income
        FROM income
        WHERE exclude_from_monthly = FALSE
        GROUP BY 1
    ),
    spend AS (
        SELECT date_trunc('month', date)::date AS month, SUM(amount) AS spending
        FROM expense
        WHERE expense_counts_in_monthly_saving(exclude_from_monthly, category,
                                               house_category)
        GROUP BY 1
    )
    SELECT s.month,
           COALESCE(i.income, 0) AS income,
           COALESCE(e.spending, 0) AS spending,
           s.saved
    FROM saved s
    LEFT JOIN inc i ON i.month = s.month
    LEFT JOIN spend e ON e.month = s.month
    ORDER BY s.month
"""


def month_start(value) -> date:
    """First day of the month of a date, datetime, Timestamp or ISO string."""
    if isinstance(value, str):
        value = date.fromisoformat(value[:10])
    if hasattr(value, "date") and callable(value.date):
        value = value.date()
    return date(value.year, value.month, 1)


def fetch_split_rows(months) -> dict:
    """{month: {(fund, is_adjustment): amount}} for the given months.

    A month that is not split is left out. Returns None when the database
    cannot be read, so callers can stay silent instead of guessing.
    """
    wanted = sorted({month_start(m) for m in months if m is not None})
    if not wanted:
        return {}
    conn = get_db_connection()
    if not conn:
        return None
    try:
        with conn.cursor() as cursor:
            cursor.execute(SPLIT_ROWS_SQL, (wanted,))
            rows = cursor.fetchall()
    except psycopg2.Error:
        return None
    finally:
        conn.close()
    split: dict = {}
    for month, fund, is_adjustment, amount in rows:
        split.setdefault(month, {})[(fund, bool(is_adjustment))] = Decimal(amount)
    return split


def fetch_month_checks() -> list[tuple]:
    """(month, income, regular spending, saved) for every split month."""
    conn = get_db_connection()
    if not conn:
        return None
    try:
        with conn.cursor() as cursor:
            cursor.execute(MONTH_CHECK_SQL)
            return [
                (month, Decimal(income), Decimal(spending), Decimal(saved))
                for month, income, spending, saved in cursor.fetchall()
            ]
    except psycopg2.Error:
        return None
    finally:
        conn.close()


# What funds paid in one month, outside the monthly saving: expenses with
# "fund withdrawal" ticked (their linked withdrawals), and the month's
# "saved from YYYY MM - adjustment" withdrawal (the month spent more than it
# earned: drawdown). Traveling is left out (trips are on Traveling Spending
# Stats).
FUND_PAID_SQL = """
    SELECT t.fund_category,
           SUM(CASE WHEN t.expense_id IS NOT NULL THEN ABS(t.amount) ELSE 0 END),
           SUM(CASE WHEN t.expense_id IS NULL THEN ABS(t.amount) ELSE 0 END)
    FROM transactions t
    LEFT JOIN expense e ON e.id = t.expense_id
    WHERE t.transaction_type = 'Withdrawal'
      AND t.fund_transfer = FALSE
      AND t.date >= %(start)s AND t.date < %(end)s
      AND (
            (t.expense_id IS NOT NULL AND COALESCE(e.category, '') <> 'Traveling')
         OR (t.expense_id IS NULL AND t.source_notes = %(note)s)
      )
      AND COALESCE(t.fund_category, '') <> fund_name_for_role('loans', 'Loans out')
    GROUP BY 1
"""

# Money moved from another fund into the house fund this month (a house cost
# paid from savings), per fund it came from; a move back out of the house fund
# undoes it (negative). Same rule as Historical Stats.
HOUSE_FROM_FUNDS_SQL = """
    SELECT COALESCE(m.fund, '(no fund)'), SUM(m.amount)
    FROM (
        SELECT src.fund_category AS fund, ABS(t.amount) AS amount
        FROM transactions t
        LEFT JOIN transactions src
          ON src.transfer_group_id = t.transfer_group_id
         AND src.transaction_type = 'Withdrawal'
         AND src.fund_transfer = TRUE
        WHERE t.transaction_type = 'Deposit'
          AND t.fund_transfer = TRUE
          AND t.fund_category = fund_name_for_role('house', 'House')
          AND COALESCE(src.fund_category, '') <> fund_name_for_role('house', 'House')
          AND t.date >= %(start)s AND t.date < %(end)s
        UNION ALL
        SELECT dst.fund_category, -ABS(t.amount)
        FROM transactions t
        LEFT JOIN transactions dst
          ON dst.transfer_group_id = t.transfer_group_id
         AND dst.transaction_type = 'Deposit'
         AND dst.fund_transfer = TRUE
        WHERE t.transaction_type = 'Withdrawal'
          AND t.fund_transfer = TRUE
          AND t.fund_category = fund_name_for_role('house', 'House')
          AND COALESCE(dst.fund_category, '') <> fund_name_for_role('house', 'House')
          AND t.date >= %(start)s AND t.date < %(end)s
    ) m
    GROUP BY 1
"""


@dataclass
class MonthFundPaid:
    """Per fund, what funds paid in one month (amounts positive)."""

    non_housing: dict[str, Decimal] = field(default_factory=dict)  # ticked expenses
    housing: dict[str, Decimal] = field(default_factory=dict)      # moved into house fund
    drawdown: dict[str, Decimal] = field(default_factory=dict)     # "- adjustment"


def fetch_month_fund_paid(month: date) -> MonthFundPaid | None:
    """What funds paid in the month, or None when the database can't be read."""
    start = month.replace(day=1)
    end = date(start.year + (start.month == 12), start.month % 12 + 1, 1)
    params = {"start": start, "end": end,
              "note": f"saved from {start.year} {start.month:02d} - adjustment"}
    conn = get_db_connection()
    if not conn:
        return None
    out = MonthFundPaid()
    try:
        with conn.cursor() as cur:
            cur.execute(FUND_PAID_SQL, params)
            for fund, expenses, adjustment in cur.fetchall():
                if expenses:
                    out.non_housing[fund] = Decimal(expenses)
                if adjustment:
                    out.drawdown[fund] = Decimal(adjustment)
            cur.execute(HOUSE_FROM_FUNDS_SQL, params)
            out.housing = {fund: Decimal(a) for fund, a in cur.fetchall() if a}
        return out
    except psycopg2.Error:
        return None
    finally:
        conn.close()
