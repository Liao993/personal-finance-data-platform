from decimal import Decimal as D

from modules.monthly_stats.calculation.saving_formula import PlanRow
from modules.monthly_stats.components.split_table import plan_frame, plan_from_frame

PLAN = [
    PlanRow("Traveling Funds", D("15"), 1),
    PlanRow("Medium-term Saving", D("25"), 2),
    PlanRow("Retirement Saving", D("50"), 3),
    PlanRow("Emergency Funds", D("10"), 4),
    PlanRow("Shared Trip Money", D("0"), 5),
]


def test_an_amount_by_hand_on_a_zero_pct_fund_is_captured():
    # 2026-12-13: typing a fixed amount on a 0%-pct fund must not be dropped.
    frame = plan_frame(PLAN)
    frame.loc[frame["Fund"] == "Shared Trip Money", "Amount by hand"] = 150.0
    month_plan, overrides = plan_from_frame(frame, PLAN)
    assert overrides == {"Shared Trip Money": D("150")}
    assert [r.fund for r in month_plan] == [r.fund for r in PLAN]


def test_unedited_table_keeps_every_fund_with_no_overrides():
    frame = plan_frame(PLAN)
    month_plan, overrides = plan_from_frame(frame, PLAN)
    assert overrides == {}
    assert len(month_plan) == len(PLAN)
