from datetime import date

import pytest
from pydantic import ValidationError

from models.expense_models import Expense
from utils.expense_rules import travel_fund_error


def test_rule():
    assert travel_fund_error("Traveling", False)
    assert travel_fund_error("Traveling", True) is None
    assert travel_fund_error("Grocery", False) is None


def _expense(**kw):
    base = dict(date=date(2026, 8, 1), items="Hotel", amount=100.0,
                category="Traveling", traveling_category="Hotel",
                trip="Trip-082026", exclude_from_monthly=False)
    base.update(kw)
    return Expense(**base)


def test_model_blocks_travel_without_fund_withdrawal():
    with pytest.raises(ValidationError, match="Fund Withdrawal Required"):
        _expense()


def test_model_accepts_travel_paid_from_fund():
    assert _expense(exclude_from_monthly=True,
                    target_fund_category="Traveling Funds").exclude_from_monthly
