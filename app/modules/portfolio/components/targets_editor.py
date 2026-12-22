"""🎯 Investment Strategy: each fund's own target % per asset class.

Step 1 pick a fund, step 2 set its %: funds never mix, each is its own 100%.
"""
from decimal import Decimal

import pandas as pd  # type: ignore
import streamlit as st  # type: ignore

from backend.portfolio_backend import fetch_targets, save_fund_targets
from modules.settings.list_editor import list_section
from utils.portfolio_allocation import strategy_ok, strategy_total, targets_by_fund
from utils.reference_data import get_fund_categories

FUND_KEY = "portfolio_strategy_fund"


def _fund_choices(holdings: pd.DataFrame, saved: dict, fund_order: list[str],
                  investment_funds: list[str]) -> list[str]:
    """Visible funds ticked "Investment fund" (display order), plus any other
    fund that holds something or has a saved strategy, so nothing goes missing."""
    used = set(holdings["fund_category"].dropna()) if not holdings.empty else set()
    wanted = (set(investment_funds) & set(get_fund_categories())) | used | set(saved)
    return [f for f in fund_order if f in wanted] + sorted(
        f for f in wanted if f not in fund_order
    )


def _fund_label(fund: str, saved: dict, used: set) -> str:
    total = strategy_total(saved.get(fund, {}))
    if total:
        return f"{fund}  ·  strategy set ({total:.2f}%)"
    if fund in used:
        return f"{fund}  ·  has holdings, no strategy yet"
    return f"{fund}  ·  no strategy yet"


def _fund_strategy(fund: str, classes: list[str], saved: dict, values_now: dict) -> None:
    st.markdown(
        f"The % of **{fund}**'s market value you want in each asset class. "
        "Leave a class at 0 if this fund doesn't use it. This fund's % must add up "
        "to **100%** (or all 0 = no strategy). For another fund, choose it in Step 1."
    )
    frame = pd.DataFrame({
        "Asset class": classes,
        "Target %": [float(saved.get(c, 0)) for c in classes],
        "Market value now": [float(values_now.get(c, 0.0)) for c in classes],
    })
    edited = st.data_editor(
        frame,
        column_config={
            "Asset class": st.column_config.TextColumn(disabled=True),
            "Target %": st.column_config.NumberColumn(
                min_value=0.0, max_value=100.0, step=0.01, format="%.2f"),
            "Market value now": st.column_config.NumberColumn(
                format="dollar", disabled=True,
                help="What this fund holds in the class today (for reference)."),
        },
        hide_index=True,
        use_container_width=True,
        num_rows="fixed",
        key=f"portfolio_strategy_{fund}",
    )
    values = {
        row["Asset class"]: Decimal(str(round(float(row["Target %"] or 0), 2)))
        for row in edited.to_dict("records")
    }
    total = strategy_total(values)
    if total == 0:
        st.info(f"Total: 0% (no strategy for {fund} yet).")
    elif strategy_ok(values):
        st.success(f"Total: {total:.2f}% ✅")
    else:
        st.error(f"Total: {total:.2f}%: must be 100% before you can save.")

    if st.button(f"💾 Save {fund} strategy", key=f"portfolio_save_strategy_{fund}",
                 disabled=not strategy_ok(values)):
        if save_fund_targets(fund, values):
            st.session_state["portfolio_strategy_flash"] = f"{fund} strategy saved."
            st.rerun()


def targets_editor(holdings: pd.DataFrame, classes: list[str], fund_order: list[str],
                   investment_funds: list[str]) -> None:
    st.subheader("🎯 Investment strategy")
    st.markdown(
        "- **What it is**: your plan for each fund, i.e. how its money should be "
        "split across asset classes (by market value).\n"
        "- **Each fund is its own 100%**: choose the fund in Step 1, set its % in "
        "Step 2.\n"
        "- **Where it shows**: 📊 Dashboard, in that fund's block (Target % column "
        "and grey bars next to what you hold).\n"
        "- **Which funds**: those ticked **Investment fund** on Admin > Funds "
        "(House and Loans out are not).\n"
        "- **Chequing cash** is added for you: each investment fund's balance in "
        "accounts ticked **Cash on Portfolio** (Admin > Accounts) shows as a CASH row "
        "in the class ticked **Account cash** below, live from Current Saving.\n"
        "- **GICs, HISA, Notice**: add them in ⚙️ Manage Holdings as type **Cash** "
        "(value = amount put in), unless that account is ticked Cash on Portfolio "
        "(then don't, or it counts twice). Add a \"GIC\" class in 📋 Asset classes "
        "if you want them separate."
    )
    if "portfolio_strategy_flash" in st.session_state:
        st.success(st.session_state.pop("portfolio_strategy_flash"))

    saved = targets_by_fund(fetch_targets())
    used = set(holdings["fund_category"].dropna()) if not holdings.empty else set()
    funds = _fund_choices(holdings, saved, fund_order, investment_funds)
    if not funds:
        st.info("No investment funds yet: tick **Investment fund** on Admin > Funds.")
        return

    st.markdown("#### Step 1: Choose the fund for this investment strategy")
    # Start on the first fund that already holds something or has a plan.
    first = next((i for i, f in enumerate(funds) if f in used or f in saved), 0)
    fund = st.selectbox(
        "Fund", funds, index=first, key=FUND_KEY, label_visibility="collapsed",
        format_func=lambda f: _fund_label(f, saved, used),
        help="Any fund, also one with no holdings yet: plan first, buy later.",
    )

    # Classes no longer listed but still in a saved strategy stay visible.
    extra = sorted({c for goals in saved.values() for c in goals} - set(classes))
    fund_now = {}
    if fund in used:
        priced = holdings[(holdings["fund_category"] == fund)
                          & holdings["market_value_cad"].notna()]
        fund_now = priced.groupby("asset_class")["market_value_cad"].sum().to_dict()

    st.markdown(f"#### Step 2: Target % by asset class for {fund}")
    _fund_strategy(fund, list(classes) + extra, saved.get(fund, {}), fund_now)

    st.divider()
    with st.expander("📋 Asset classes: add, rename, hide, reorder"):
        list_section("asset_classes")
