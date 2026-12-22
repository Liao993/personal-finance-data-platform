"""Plain deposits and withdrawals (MONEY_RULES.md): money that is not mine
(a damage deposit, a loan) and giving it back. Never income or spending."""
import datetime as dt
from decimal import Decimal as D

import pytest

from backend import transaction_backend as tb
from modules.historical import view_data as vd
from modules.transaction.plain_deposit_form import (
    DEPOSIT, WITHDRAWAL, build_plain_transaction,
)
from utils import money_rules as r

Y26 = dt.date(2026, 3, 1)
DAY = dt.date(2026, 12, 1)


def test_deposit_and_withdrawal_rows():
    dep = build_plain_transaction(DEPOSIT, DAY, "Main Chequing", "Joe", 1000, " damage deposit ")
    assert (dep["transaction_type"], dep["amount"], dep["fund_category"],
            dep["source_notes"], dep["others_money"]) == (
        "Deposit", D("1000.00"), "Joe", "damage deposit", True)
    out = build_plain_transaction(WITHDRAWAL, DAY, "Main Chequing", "Joe", 400)
    assert (out["amount"], out["source_notes"], out["others_money"]) == (D("-400.00"), None, True)


def test_amount_must_be_positive():
    with pytest.raises(ValueError):
        build_plain_transaction(DEPOSIT, DAY, "Main Chequing", "Joe", 0)


def test_insert_writes_the_flag():
    assert "others_money" in tb._transaction_insert_query()
    values = tb._transaction_values({
        "date": DAY, "account_name": "Main Chequing", "transaction_type": "Deposit",
        "amount": 1, "fund_category": "Joe", "source_notes": None,
        "transfer_to_account": None, "others_money": True,
    })
    assert values[-1] is True
    assert tb._transaction_insert_query().count("%s") == len(values)


def test_historical_plain_moves_are_not_income_or_spending():
    """Joe's 10k comes in, 3k moves to Medium-term, 2k is lent on to Peter,
    5k is given back. Joe is a normal row in "Your funds"."""
    base = r.MonthFacts(
        income=[(Y26, "Salary", False, True, D("8000"))],
        saved=[(Y26, "Medium", D("2000"))],
    )
    with_joe = r.MonthFacts(
        income=base.income, saved=base.saved,
        other_deposits=[(Y26, "Joe", D("10000"))],          # plain deposit
        withdrawals=[(Y26, "Joe", D("5000"))],              # plain withdrawal
        fund_moves=[(Y26, "Joe", "Medium", D("3000")),
                    (Y26, "Joe", "Loans out", D("2000"))],
    )
    t0 = r.totals_by_period(base, "House", lambda m: m.year, "Loans out").totals[2026]
    t = r.totals_by_period(with_joe, "House", lambda m: m.year, "Loans out").totals[2026]
    assert t.monthly_income == t0.monthly_income
    assert t.one_time_income == t0.one_time_income == 0
    assert t.paid_from_funds == t0.paid_from_funds == 0
    assert t.drawdown == t0.drawdown == 0
    assert r.money_check(t).not_split == r.money_check(t0).not_split
    sel = vd.select(with_joe, "House", 2026, average=False, loans_fund="Loans out")
    df = vd.fund_table_frame(sel, ["House", "Loans out"], ["Medium"]).set_index("Fund")
    assert df.loc["Medium", "Deposits"] == 2000 + 3000
    assert df.loc["Joe", "Deposits"] == 10000 - 3000
    assert df.loc["Joe", "Withdrawals"] == 5000 + 2000
    assert df.loc["Joe", "Net change"] == 0
