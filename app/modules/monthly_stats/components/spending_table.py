"""Monthly Saving Calculation: the month's spending and where each dollar went.

Same ideas as Historical Stats, for one month:
- the spending table follows Historical's first chart: housing and
  non-housing, each split into the monthly budget part and the part paid
  from funds;
- the 100% bar is Historical's "Where each dollar of cash went": 100% =
  monthly earning + drawdown (the Emergency "- adjustment" when the month
  spent more than it earned).
"""
from __future__ import annotations

from decimal import Decimal

import pandas as pd  # type: ignore
import streamlit as st  # type: ignore

from utils.money_rules import HOUSING, NON_HOUSING
from utils.formatting import money

BUDGET = "Monthly budget"
FROM_FUNDS = "Paid from funds"
TOTAL = "Total"
TOTAL_ROW = "Total spending"


def _sum(amounts) -> float:
    return float(sum((Decimal(str(a)) for a in amounts), Decimal("0")))


def breakdown_rows(non_housing, house_deposit, income, paid=None) -> pd.DataFrame:
    """One row per part (Housing, Non-housing) and a total row.

    Monthly budget = what the month paid (housing = house deposit, non-housing =
    expenses that count in the monthly saving). Paid from funds = money moved
    into the house fund (housing) and expenses with fund withdrawal ticked
    (non-housing). No % column: the 100% bar next to the table shows each
    part's share of the month's cash.
    """
    housing_funds = _sum(paid.housing.values()) if paid else 0.0
    non_housing_funds = _sum(paid.non_housing.values()) if paid else 0.0
    rows = pd.DataFrame({
        "Spending": [HOUSING, NON_HOUSING],
        BUDGET: [float(house_deposit or 0), float(non_housing or 0)],
        FROM_FUNDS: [housing_funds, non_housing_funds],
    })
    rows.loc[len(rows)] = [TOTAL_ROW, rows[BUDGET].sum(), rows[FROM_FUNDS].sum()]
    rows[TOTAL] = rows[BUDGET] + rows[FROM_FUNDS]
    return rows


def _money(value: float) -> str:
    return money(value)


def display_spending_breakdown(month, non_housing, income, house_deposit) -> None:
    """The month's spending in one table (monthly budget + paid from funds)."""
    from backend.saving_check_backend import fetch_month_fund_paid  # DB read

    paid = fetch_month_fund_paid(month)
    rows = breakdown_rows(non_housing, house_deposit, income, paid)
    total = float(rows[TOTAL].iloc[-1])
    st.markdown(
        "<h3 style='text-align: center;'>Spending - Total: "
        f"<span style='color: #e05a5a; font-size: 28px; font-weight: bold;'>"
        f"{_money(total)}</span></h3>",
        unsafe_allow_html=True,
    )
    st.write(f"Total Income: {_money(float(income or 0))}")
    money_cols = [BUDGET, FROM_FUNDS, TOTAL]
    is_total = [s == TOTAL_ROW for s in rows["Spending"]]
    styled = (rows.style.format({c: "${:,.2f}" for c in money_cols})
              .apply(lambda r: ["background-color: rgba(127, 127, 127, 0.18); "
                                "font-weight: bold" if is_total[r.name] else ""
                                for _ in r], axis=1))
    st.dataframe(styled, hide_index=True, width="stretch")

    lines = [
        "**Monthly budget** = paid from this month's income: the house transfer "
        "(housing) and everyday expenses (non-housing).",
        "**Paid from funds** = expenses with *fund withdrawal* ticked, and money moved "
        "into the house fund. They don't lower this month's saving. Loans out (money "
        "owed to you) is not here.",
    ]
    if paid:
        by_fund: dict[str, Decimal] = {}
        for part in (paid.housing, paid.non_housing):
            for fund, amount in part.items():
                by_fund[fund] = by_fund.get(fund, Decimal("0")) + amount
        if by_fund:
            lines.append("**Funds used:** " + ", ".join(
                f"{fund} {_money(float(a))}" for fund, a in sorted(by_fund.items())))
    lines.append("Travel is not here: see Traveling Spending Stats.")
    st.caption("\n".join(f"- {line}" for line in lines))


def month_dollar_frame(label, income, house, non_housing, saved: dict) -> pd.DataFrame:
    """One 100% bar for the month, as Historical's third chart: 100% = income +
    drawdown. ``saved`` = {fund: amount} of this split (0s left out). When the
    month spent more than it earned, the drawdown fills the gap, so housing +
    non-housing is 100%."""
    from modules.historical.view_data import NOT_SPLIT

    income, house, non_housing = float(income or 0), float(house or 0), float(non_housing or 0)
    saved = {f: float(a) for f, a in saved.items() if a and float(a) > 0}
    spending = house + non_housing
    drawdown = max(spending + sum(saved.values()) - income, 0.0)
    cash = income + drawdown
    parts = [(HOUSING, house), (NON_HOUSING, non_housing), *saved.items()]
    left = cash - sum(a for _, a in parts)
    if left > 0.005:
        parts.append((NOT_SPLIT, left))
    rows = [{"label": label, "part": p, "share": (a / cash if cash else 0.0), "amount": a}
            for p, a in parts if a]
    return pd.DataFrame(rows, columns=["label", "part", "share", "amount"])


def display_month_dollar_chart(goal_date, income, house, non_housing, split: dict) -> None:
    """Historical's "Where each dollar of cash went", for this one month."""
    from modules.historical import charts
    from utils.funds import ROLES, get_funds

    funds = get_funds()
    label = goal_date.strftime("%Y-%m")
    df = month_dollar_frame(label, income, house, non_housing, split)
    st.markdown("<h3 style='text-align: center;'>Where each dollar of cash went</h3>",
                unsafe_allow_html=True)
    st.caption("100% = income counted monthly + Emergency fund (the adjustment when the "
               "month spent more than it earned). The same chart as Historical Stats.")
    if df.empty:
        st.info("No income or spending in this month.")
        return
    role_by_fund = {getattr(funds, role): role for role in ROLES}
    colors = charts.fund_colors(list(split), role_by_fund)
    fig = charts.dollar_chart(df, colors, "")
    fig.update_layout(height=300, margin=dict(t=90, b=30),
                      legend=dict(orientation="h", yanchor="bottom", y=1.05, x=0))
    st.plotly_chart(fig, width="stretch")
