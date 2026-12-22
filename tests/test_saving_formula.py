"""Monthly Saving split by each fund's % (Admin > Funds)."""
from decimal import Decimal as D

import pytest

from modules.monthly_stats.calculation.saving_formula import (
    PlanRow, check_plan, flex_fund, plan_from_settings, split_by_percent,
)
from utils.funds import FundSetting

PLAN = [
    PlanRow("Retirement Saving", D("50"), 3),
    PlanRow("Medium-term Saving", D("25"), 2),
    PlanRow("Emergency Funds", D("10"), 4),
    PlanRow("Traveling Funds", D("15"), 1),
]


def test_worked_example_flex_fund_takes_the_rest():
    amounts = split_by_percent(D("2000.35"), PLAN)
    assert amounts == {
        "Retirement Saving": D("1000.18"), "Medium-term Saving": D("500.09"),
        "Emergency Funds": D("200.04"), "Traveling Funds": D("300.04"),
    }
    assert sum(amounts.values()) == D("2000.35")


def test_split_adds_up_to_the_cent():
    for pool in ("1500.35", "1234.57", "2999.99", "0.01", "0.03", 0.1 + 0.2 + 1500):
        amounts = split_by_percent(pool, PLAN)
        total = D(repr(pool)) if isinstance(pool, float) else D(pool)
        assert sum(amounts.values()) == total.quantize(D("0.01"))
        assert all(a >= 0 and a == a.quantize(D("0.01")) for a in amounts.values())


def test_short_month_saves_zero_everywhere():
    assert set(split_by_percent(D("-400"), PLAN).values()) == {D("0.00")}
    assert set(split_by_percent(0, PLAN).values()) == {D("0.00")}


def test_amount_by_hand_and_flex_takes_the_rest():
    amounts = split_by_percent(D("2000"), PLAN, {"Emergency Funds": 300,
                                                 "Traveling Funds": 999})  # flex: ignored
    assert amounts["Emergency Funds"] == D("300.00")
    assert amounts["Retirement Saving"] == D("1000.00")
    assert amounts["Traveling Funds"] == D("2000") - D("300") - D("1000") - D("500")


def test_amounts_by_hand_above_the_pool_are_refused():
    with pytest.raises(ValueError):
        split_by_percent(D("100"), PLAN, {"Retirement Saving": 200})


def test_flex_is_first_adjust_order_with_a_pct():
    assert flex_fund(PLAN) == "Traveling Funds"
    no_travel = [PlanRow("Traveling Funds", D("0"), 1), *PLAN[:3]]
    assert flex_fund(no_travel) == "Medium-term Saving"


def test_rounding_never_makes_the_flex_fund_negative():
    plan = [PlanRow("A", D("33.33"), 2), PlanRow("B", D("33.34"), 3),
            PlanRow("C", D("33.33"), 1)]
    for pool in ("0.01", "0.02", "1.00", "10.01"):
        amounts = split_by_percent(pool, plan)
        assert min(amounts.values()) >= 0
        assert sum(amounts.values()) == D(pool)


def test_plan_from_settings_uses_admin_and_skips_house_loans_hidden():
    settings = [
        FundSetting("Traveling Funds", "short_term", D("15"), 1, 20, is_trip_fund=True),
        FundSetting("Retirement Saving", "long_term", D("85"), 3, 40),
        FundSetting("Car Repair", "short_term", D("0"), 2, 30),      # 0% today, can get one
        FundSetting("No order", "other", D("0"), None, 50),         # no Adjust order
        FundSetting("Old fund", "other", D("0"), 5, 60, is_active=False),
        FundSetting("House", "house", D("0"), 6, 70),
        FundSetting("Loans out", "loans", D("0"), 7, 80),
    ]
    plan = plan_from_settings(settings)
    assert [r.fund for r in plan] == ["Traveling Funds", "Car Repair", "Retirement Saving"]
    assert check_plan(plan) == []
    assert check_plan(plan[:2]) == ["The % add up to 15.00, not 100."]
    assert check_plan([]) and "Admin" in check_plan([])[0]


def test_month_with_no_income_and_no_expenses_does_not_crash(monkeypatch):
    import datetime as dt
    import pandas as pd
    from modules.monthly_stats.calculation import saving_calculation as sc
    monkeypatch.setattr(sc, "fetch_monthly_income", lambda y, m: 0.0)
    monkeypatch.setattr(sc, "fetch_monthly_regular_expenses", lambda y, m: pd.DataFrame())
    month = sc.month_pool(dt.date(2027, 2, 1), 2150.0)
    assert month.pool == D("-2150.00")       # house paid with no income
    assert month.shortfall == D("2150.00")   # the cover fund pays it
    assert set(split_by_percent(month.pool, PLAN).values()) == {D("0.00")}


def test_saving_rows_write_one_deposit_per_fund_and_the_house():
    # 2026-12-13: one account for everything, house deposit included (no
    # separate house deposit account any more).
    import datetime as dt
    from modules.monthly_stats.middle_layer.monthly_saving import saving_rows
    amounts = split_by_percent(D("1000"), PLAN)
    rows = saving_rows(dt.date(2027, 3, 31), amounts, D("1200"), "Chequing", "House")
    assert [r["fund_category"] for r in rows] == [*amounts, "House"]
    assert {r["source_notes"] for r in rows} == {"saved from 2027 03"}
    assert {r["account_name"] for r in rows} == {"Chequing"}
    assert rows[-1]["amount"] == 1200.0
    assert round(sum(r["amount"] for r in rows[:-1]), 2) == 1000.0


def test_set_saving_pcts_needs_100():
    from backend.settings_backend import set_saving_pcts

    class Cursor:
        rowcount = 1
        calls = []

        def execute(self, sql, params):
            self.calls.append(params)

    cursor = Cursor()
    assert set_saving_pcts(cursor, {"A": "60", "B": 40}) == 2
    with pytest.raises(ValueError):
        set_saving_pcts(Cursor(), {"A": 60, "B": 30})


def test_breakdown_adds_money_paid_from_funds():
    from decimal import Decimal as D
    from backend.saving_check_backend import MonthFundPaid
    from modules.monthly_stats.components.spending_table import (
        BUDGET, FROM_FUNDS, TOTAL, breakdown_rows)
    paid = MonthFundPaid(non_housing={"Emergency Funds": D("100")},
                         housing={"Medium-term Saving": D("5000")})
    rows = breakdown_rows(319.35, 0, 4000, paid).set_index("Spending")
    assert rows.loc["Non-housing", FROM_FUNDS] == 100.0
    assert rows.loc["Housing", TOTAL] == 5000.0
    assert rows.loc["Total spending", BUDGET] == 319.35
    assert round(rows.loc["Total spending", TOTAL], 2) == 5419.35


def test_month_dollar_bar_is_100_percent_of_income_plus_drawdown():
    from modules.monthly_stats.components.spending_table import month_dollar_frame
    normal = month_dollar_frame("2027-03", 4000, 0, 319.35, {"Retirement": 2500, "Travel": 400})
    assert round(normal["share"].sum(), 6) == 1.0          # rest = "Not split yet"
    short = month_dollar_frame("2027-02", 0, 2150, 300, {"Retirement": 0})
    assert list(short["part"]) == ["Housing", "Non-housing"]
    assert round(short["share"].sum(), 6) == 1.0           # drawdown fills the gap


def test_effective_pcts_reflect_the_real_amount_not_the_typed_pct():
    # 2026-12-13: typing an Amount by hand should change the % shown.
    from modules.monthly_stats.calculation.saving_formula import effective_pcts
    amounts = split_by_percent(D("1000"), PLAN, {"Emergency Funds": D("200")})
    pcts = effective_pcts(amounts, D("1000"))
    assert pcts["Emergency Funds"] == D("20.00")  # not the plan's 10%
    assert sum(pcts.values()) == D("100.00")


def test_effective_pcts_zero_on_a_short_month():
    from modules.monthly_stats.calculation.saving_formula import effective_pcts
    amounts = split_by_percent(D("-400"), PLAN)
    assert set(effective_pcts(amounts, D("-400")).values()) == {D("0.00")}


def test_a_zero_pct_fund_with_no_override_still_gets_zero_not_dropped():
    # 2026-12-13: every fund in the plan stays in the split, even at 0%.
    zero_fund = PlanRow("Car Repair", D("0"), 5)
    amounts = split_by_percent(D("1000"), [*PLAN, zero_fund])
    assert amounts["Car Repair"] == D("0.00")
    assert sum(amounts.values()) == D("1000.00")


def test_a_zero_pct_fund_can_still_take_an_amount_by_hand():
    # 2026-12-13: an Amount by hand works even when the fund is at 0%.
    zero_fund = PlanRow("Car Repair", D("0"), 5)
    amounts = split_by_percent(D("1000"), [*PLAN, zero_fund], {"Car Repair": D("50")})
    assert amounts["Car Repair"] == D("50.00")
    assert sum(amounts.values()) == D("1000.00")
