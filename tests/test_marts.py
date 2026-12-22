"""Report pages read dbt marts (utils/marts.py); the Historical backend splits
the long mart back into MonthFacts."""
import datetime as dt
from decimal import Decimal

import pandas as pd
import pytest

from backend import historical_backend as hb
from utils import marts


def test_mart_sql_fills_the_quoted_schema(monkeypatch):
    monkeypatch.setenv("DBT_SCHEMA", "dbt_budget")
    assert marts.mart_sql("SELECT * FROM {schema}.mart_x") == 'SELECT * FROM "dbt_budget".mart_x'


def test_mart_sql_refuses_a_strange_schema(monkeypatch):
    monkeypatch.setenv("DBT_SCHEMA", "x; DROP TABLE income")
    with pytest.raises(ValueError):
        marts.dbt_schema()


def test_long_rows_become_month_facts():
    m = dt.date(2025, 1, 1)
    rows = pd.DataFrame([
        {"fact": "income", "month": m, "fund": None, "to_fund": None, "category": None,
         "source": "Salary", "payer": "Company A", "is_excluded": False, "is_regular": True,
         "amount": Decimal("100")},
        {"fact": "fund_move", "month": m, "fund": "A", "to_fund": "B", "category": None,
         "source": None, "payer": None, "is_excluded": None, "is_regular": None,
         "amount": Decimal("5")},
        {"fact": "moved_into_house", "month": m, "fund": "A", "to_fund": None, "category": None,
         "source": None, "payer": None, "is_excluded": None, "is_regular": None,
         "amount": Decimal("-2")},
    ]).astype(object)
    facts = hb.month_facts_from_rows(rows)
    assert facts.income == [(m, "Salary", False, True, Decimal("100"), "Company A")]
    assert facts.fund_moves == [(m, "A", "B", Decimal("5"))]
    assert facts.house_from_funds == [(m, "A", Decimal("-2"))]
    assert facts.spending == [] and facts.drawdown == []


def test_category_month_frame_puts_housing_first_and_shares_add_up():
    from modules.historical.view_data import Selection, category_month_frame
    from utils.money_rules import PeriodView
    jan, feb = dt.date(2025, 1, 1), dt.date(2025, 2, 1)
    sel = Selection(PeriodView(), [jan, feb], ["Jan", "Feb"], PeriodView(), 2025, False)
    rows = pd.DataFrame([
        {"month": jan, "category": "Grocery", "is_housing": False, "amount": Decimal("100")},
        {"month": jan, "category": "Housing", "is_housing": True, "amount": Decimal("300")},
        {"month": feb, "category": "Others", "is_housing": False, "amount": Decimal("50")},
        {"month": dt.date(2024, 12, 1), "category": "Grocery", "is_housing": False,
         "amount": Decimal("999")},
    ])
    df = category_month_frame(sel, rows, [])
    jan_rows = df[df.label == "Jan"]
    assert list(jan_rows.category) == ["Housing", "Grocery"]
    assert jan_rows.share.sum() == pytest.approx(1.0)
    assert list(df[df.label == "Feb"].amount) == [50.0]
