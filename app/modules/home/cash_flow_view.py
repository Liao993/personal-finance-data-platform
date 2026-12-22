"""Cash flow view on Home: deposit and spending KPIs, notes, legend and Sankey."""
from decimal import Decimal

import pandas as pd  # type: ignore
import streamlit as st  # type: ignore

from modules.cash_flow.flows import (
    FROM_EARLIER, INCOME_GROUP, INVESTMENT_GROUP, KEPT_IN_FUNDS, PEOPLE_GROUP,
    SPENT_FROM_FUNDS, cash_flow_links, deposits_by_group, extra_split, monthly_saving,
    other_deposits, overspent, total_regular_spending,
)
from modules.cash_flow.flows import INCOME, INVESTMENT, KEPT, SAVING, SPENDING, WITHDRAWAL
from modules.cash_flow.sankey_chart import KIND_COLORS, sankey_figure
from utils.formatting import money


def cash_flow_view(totals, label):
    links = cash_flow_links(totals)

    def flow_sum(**match) -> Decimal:
        return sum(
            (l.value for l in links
             if all(getattr(l, k) == v for k, v in match.items())),
            Decimal("0"),
        )

    saving = monthly_saving(totals)
    groups = deposits_by_group(totals)
    income = totals.monthly_income
    spending = total_regular_spending(totals)

    def share(part: Decimal, words: str) -> str | None:
        """Part of the income counted monthly, e.g. '62% of monthly income'."""
        return f"{part / income:.0%} {words}" if income > 0 else None

    st.markdown("**Deposits: what came in**")
    d1, d2, d3, d4 = st.columns(4)
    d1.metric(INCOME_GROUP, money(groups.get(INCOME_GROUP, Decimal("0"))),
              help="Income counted monthly: what pays regular spending and makes the monthly saving.")
    d2.metric("Investment", money(groups.get(INVESTMENT_GROUP, Decimal("0"))),
              help="One-time income (marked 'exclude from monthly') whose source is ticked "
                   "'Investment' in Admin > Categories & accounts > Income sources. "
                   "It goes straight to a fund. "
                   "Investment income counted monthly is part of Monthly income.")
    d3.metric("Other money", money(groups.get(PEOPLE_GROUP, Decimal("0"))),
              help="Money from people, and income marked 'exclude from monthly' "
                   "(not investment). It goes straight to a fund.")
    d4.metric("All deposits", money(sum(groups.values(), Decimal("0"))))

    st.markdown("**Where it went**")
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Regular spending", money(spending),
              delta=share(spending, "of monthly income"), delta_color="off", delta_arrow="off",
              help="Housing (the monthly deposit into the House fund) + non-housing "
                   "expenses that count in the monthly saving (no fund withdrawals, "
                   "never Traveling). The % is of income counted monthly.")
    k2.metric("Monthly saving", money(saving),
              delta=share(saving, "saving rate"), delta_color="off", delta_arrow="off",
              help="Income counted monthly − regular spending (housing included); you "
                   "split it across the funds. Saving rate = monthly saving ÷ income counted monthly, so it "
                   "and the spending share add up to 100%.")
    k3.metric("Spent from funds", money(flow_sum(target=SPENT_FROM_FUNDS)),
              help="Fund withdrawals: expenses a fund paid for, plus money moved into "
                   "the house fund (a house cost paid from savings).")
    k4.metric("Kept in funds", money(flow_sum(target=KEPT_IN_FUNDS)),
              help="Money that came into a fund this period and stayed there. Moves "
                   "between funds are left out, so it is not the balance on "
                   "Current Saving Status.")
    notes = []
    straight = sum(other_deposits(totals).values(), Decimal("0"))
    if straight > 0:
        notes.append(f"{money(straight)} went direct to funds (other money and "
                     "investment not counted monthly), outside the monthly saving.")
    earlier = flow_sum(source=FROM_EARLIER)
    if earlier > 0:
        notes.append(f"{money(earlier)} was taken from earlier savings: a fund spent "
                     "more than it received in this period.")
    if overspent(totals) > 0:
        notes.append(f"Regular spending was {money(overspent(totals))} more than "
                     "monthly income: that part was paid from money already saved.")
    if extra_split(totals) > 0:
        notes.append(f"You split {money(extra_split(totals))} more into funds than "
                     "income − spending: that part came from money already saved.")
    for note in notes:
        st.caption(note)

    if not links:
        st.info(f"No income, expenses or fund movements in {label}.")
        return
    _legend()
    st.plotly_chart(sankey_figure(links), width="stretch")
    st.caption(
        "Left: the three kinds of deposit. Monthly income pays regular spending "
        "and makes the monthly saving; investment and other money go direct to a "
        "fund. Then what each fund kept or spent. Hover for amounts."
    )
    with st.expander("See the numbers"):
        st.dataframe(
            pd.DataFrame(
                [(l.source, l.target, float(l.value)) for l in links],
                columns=["From", "To", "Amount"],
            ),
            hide_index=True,
            width="stretch",
            column_config={"Amount": st.column_config.NumberColumn(format="$%.2f")},
        )


LEGEND = [
    (SAVING, "Monthly saving into funds"),
    (INCOME, "Other money, direct to fund"),
    (INVESTMENT, "Investment, direct to fund"),
    (SPENDING, "Regular spending"),
    (KEPT, "Kept in funds"),
    (WITHDRAWAL, "Spent from funds / taken from earlier savings"),
]


def _legend():
    chips = "".join(
        f"<span style='display:inline-flex;align-items:center;margin-right:18px;'>"
        f"<span style='width:14px;height:14px;border-radius:3px;margin-right:6px;"
        f"background:{KIND_COLORS[kind]};display:inline-block;'></span>{text}</span>"
        for kind, text in LEGEND
    )
    st.markdown(f"<div style='font-size:14px;margin:4px 0 2px;'>{chips}</div>",
                unsafe_allow_html=True)
