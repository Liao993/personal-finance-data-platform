"""Input models keep money as Decimal cents, never float (CLAUDE.md conventions)."""
from datetime import date, datetime
from decimal import Decimal

import numpy as np

from models.expense_models import Expense
from models.income_models import Income
from models.transaction_models import Transaction


def test_transaction_amount_is_decimal_cents():
    t = Transaction(date=datetime(2027, 1, 31), account_name="Main Chequing",
                    transaction_type="Deposit", amount=0.1 + 0.2,
                    fund_category="Traveling Funds")
    assert t.amount == Decimal("0.30") and isinstance(t.amount, Decimal)


def test_numpy_numbers_from_data_editors_are_accepted():
    t = Transaction(date=datetime(2027, 1, 31), account_name="Main Chequing",
                    transaction_type="Deposit", amount=np.int64(5),
                    fund_category="Traveling Funds")
    assert t.amount == Decimal("5.00")


def test_income_and_expense_round_half_up():
    income = Income(date=date(2027, 1, 15), amount="1234.565", source="Salary")
    assert income.amount == Decimal("1234.57")
    expense = Expense(date=date(2027, 1, 3), items="Bread", amount=np.float64(12.3),
                      category="Grocery", split_amount_1=np.float64(0))
    assert expense.amount == Decimal("12.30")
    assert expense.split_amount_1 == Decimal("0.00")
