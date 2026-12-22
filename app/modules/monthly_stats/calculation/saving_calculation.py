"""The month's saving pool: income counted monthly - regular spending - the
house deposit (MONEY_RULES.md). The page splits the pool by each fund's %."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

import pandas as pd  # type: ignore
import streamlit as st  # type: ignore

from backend.expense_backend import fetch_monthly_regular_expenses  # type: ignore
from backend.income_backend import fetch_monthly_income  # type: ignore
from modules.monthly_stats.calculation.saving_formula import ZERO, to_cents  # type: ignore


@dataclass
class MonthPool:
    goal_date: date
    income: Decimal = ZERO
    regular_spending: Decimal = ZERO
    home_deposit: Decimal = ZERO
    expenses: pd.DataFrame = field(
        default_factory=lambda: pd.DataFrame(columns=["date", "amount", "category"]))

    @property
    def pool(self) -> Decimal:
        """Money left to split. Below 0 = the month spent more than it earned."""
        return self.income - self.regular_spending - self.home_deposit

    @property
    def shortfall(self) -> Decimal:
        return max(-self.pool, ZERO)


def month_pool(goal_date: date, home_deposit) -> MonthPool:
    """Income and regular spending of the month (0 when nothing is recorded,
    never an error)."""
    month = MonthPool(goal_date=goal_date, home_deposit=to_cents(home_deposit or 0))
    income = fetch_monthly_income(goal_date.year, goal_date.month)
    # A failed read returns a list: treated as 0.
    month.income = to_cents(income) if isinstance(income, (int, float, Decimal)) else ZERO

    expenses = fetch_monthly_regular_expenses(goal_date.year, goal_date.month)
    if expenses is not None and not expenses.empty:
        # Trips are paid from the trip fund, never from the month: leave out
        # the Traveling category even when fund withdrawal is not ticked
        # (older trips were recorded before that tick).
        month.expenses = expenses[expenses["category"] != "Traveling"]
        month.regular_spending = sum((to_cents(a) for a in month.expenses["amount"]), ZERO)
    else:
        st.info("No regular expenses in this month (every expense was paid from a "
                "fund, or none is recorded yet). Regular spending counts as $0.")
    return month
