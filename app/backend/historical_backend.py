"""Read the monthly facts behind Historical Stats from the dbt mart
mart_historical_month_facts (the rules live in its SQL; MONEY_RULES.md is
the spec). This module only splits the long table back into MonthFacts.
"""
from __future__ import annotations

from utils.marts import read_mart
from utils.money_rules import MonthFacts

# fact -> the mart columns of each MonthFacts tuple, in order
_SHAPES = {
    "income": ("month", "source", "is_excluded", "is_regular", "amount", "payer"),
    "spending": ("month", "category", "amount"),
    "saved": ("month", "fund", "amount"),
    "direct_income": ("month", "fund", "source", "amount"),
    "drawdown": ("month", "amount"),
    "fund_spending": ("month", "category", "fund", "amount"),
    "withdrawals": ("month", "fund", "amount"),
    "house_from_funds": ("month", "fund", "amount"),
    "fund_moves": ("month", "fund", "to_fund", "amount"),
    "other_deposits": ("month", "fund", "amount"),
}
# MonthFacts field -> fact name in the mart
_FACT = {
    "income": "income", "spending": "spending", "saved": "saved",
    "direct_income": "direct_income", "drawdown": "drawdown",
    "fund_spending": "fund_spending", "withdrawals": "withdrawals",
    "house_from_funds": "moved_into_house", "fund_moves": "fund_move",
    "other_deposits": "other_deposit",
}


def month_facts_from_rows(df) -> MonthFacts:
    """Split the mart's rows (a DataFrame) into the MonthFacts lists."""
    facts = MonthFacts()
    for field, columns in _SHAPES.items():
        part = df[df["fact"] == _FACT[field]]
        rows = [tuple(None if v != v else v for v in row)  # NaN -> None
                for row in part[list(columns)].itertuples(index=False, name=None)]
        setattr(facts, field, rows)
    return facts


def fetch_month_facts() -> MonthFacts | None:
    """Every month's facts (all years); None when the views can't be read.

    House, Loans out and the Emergency (cover) fund are found in SQL by role.
    """
    df = read_mart("SELECT * FROM {schema}.mart_historical_month_facts")
    if df is None:
        return None
    return month_facts_from_rows(df.astype(object))


def fetch_spending_by_category_month():
    """Regular spending per month and category, Housing included
    (dbt mart_spending_category_monthly). None when it can't be read."""
    return read_mart("""
        SELECT month, category, is_housing, amount
        FROM {schema}.mart_spending_category_monthly
    """)

