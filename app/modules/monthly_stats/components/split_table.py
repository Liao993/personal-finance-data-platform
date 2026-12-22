"""The month's split table: each fund's % (from Admin, changeable for this
month) and an optional amount by hand."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation

import pandas as pd  # type: ignore
import streamlit as st  # type: ignore

from modules.monthly_stats.calculation.saving_formula import PlanRow

FUND = "Fund"
ORDER = "Adjust order"
PCT = "% this month"
BY_HAND = "Amount by hand"


def plan_frame(plan: list[PlanRow]) -> pd.DataFrame:
    return pd.DataFrame({
        FUND: [r.fund for r in plan],
        ORDER: [r.adjust_order for r in plan],
        PCT: [float(r.pct) for r in plan],
        BY_HAND: [None] * len(plan),
    })


def _decimal(value) -> Decimal | None:
    if value is None or (isinstance(value, float) and pd.isna(value)) or value == "":
        return None
    try:
        return Decimal(repr(value) if isinstance(value, float) else str(value))
    except (InvalidOperation, ValueError):
        return None


def plan_from_frame(frame: pd.DataFrame, plan: list[PlanRow]):
    """(this month's plan, hand amounts) from the edited table. Every fund in
    the plan stays in the split, even at 0% with no amount by hand - it just
    gets $0 (MONEY_RULES.md): an amount by hand works on any fund, 0% or not.
    """
    by_name = {r.fund: r for r in plan}
    month_plan, overrides = [], {}
    for _, row in frame.iterrows():
        base = by_name.get(row[FUND])
        if base is None:
            continue
        pct = (_decimal(row[PCT]) or Decimal("0")).quantize(Decimal("0.01"))
        month_plan.append(PlanRow(base.fund, pct, base.adjust_order))
        amount = _decimal(row[BY_HAND])
        if amount is not None:
            overrides[base.fund] = amount
    return month_plan, overrides


def split_editor(goal_date, plan: list[PlanRow]):
    """Show the table; returns (this month's plan, hand amounts)."""
    key = f"split_{goal_date:%Y%m}_" + "_".join(f"{r.fund}:{r.pct}" for r in plan)
    edited = st.data_editor(
        plan_frame(plan),
        key=key,
        hide_index=True,
        width="stretch",
        disabled=[FUND, ORDER],
        column_config={
            FUND: st.column_config.TextColumn(FUND),
            ORDER: st.column_config.NumberColumn(
                ORDER, format="%d",
                help="From Admin. #1 with a % takes the leftover cent and later edits "
                     "to the month; a short month cuts funds in this order."),
            PCT: st.column_config.NumberColumn(
                PCT, min_value=0.0, max_value=100.0, step=0.01, format="%.2f",
                help="Change for this month only. Tick 'Make these % my new default' "
                     "below to keep them in Admin. The % shown on the KPI cards below "
                     "always reflects the actual amount - type an Amount by hand and "
                     "its % updates to match."),
            BY_HAND: st.column_config.NumberColumn(
                BY_HAND, min_value=0.0, step=0.01, format="%.2f",
                help="Optional: a fixed amount for this month instead of the %, on any "
                     "fund (0% included). The fund #1 in Adjust order always takes the "
                     "rest."),
        },
    )
    return plan_from_frame(edited, plan)
