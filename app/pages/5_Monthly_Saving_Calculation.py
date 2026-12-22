import streamlit as st  # type: ignore
import pandas as pd  # type: ignore

from backend.settings_backend import set_saving_pcts
from backend.transaction_backend import fetch_transaction_deposit_check
from modules.historical import charts
from modules.monthly_stats.calculation.saving_calculation import month_pool
from modules.monthly_stats.calculation.saving_formula import (
    check_plan, effective_pcts, flex_fund, plan_from_settings, split_by_percent,
)
from modules.monthly_stats.components.goal_form import financial_goals_form
from modules.monthly_stats.components.savingKpi import display_saving_kpis
from modules.monthly_stats.components.split_table import split_editor
from modules.monthly_stats.components.spending_table import (
    display_month_dollar_chart, display_spending_breakdown,
)
from modules.monthly_stats.middle_layer.monthly_saving import save_month
from modules.saving_feedback import show_month_check
from modules.settings.list_editor import run_in_transaction
from utils.funds import ROLES, get_fund_settings, get_funds
from utils.reference_data import clear_reference_cache

st.set_page_config(page_title="Monthly Saving Calculation", page_icon="💰", layout="wide")

ADMIN_LINK = "Admin > Categories & accounts > Funds"


def fund_colours(names) -> dict:
    """The same colours as Historical Stats (built-in funds keep theirs)."""
    funds = get_funds()
    role_by_fund = {getattr(funds, role): role for role in ROLES}
    return charts.fund_colors(list(names), role_by_fund)


def rerun_preview(goal_date, amounts: dict, home_deposit) -> pd.DataFrame:
    """Saved now vs after Rerun, per fund (house deposit included)."""
    saved = fetch_transaction_deposit_check(goal_date.year, goal_date.month)
    now = (saved.groupby("fund_category")["amount"].sum().map(float).to_dict()
           if not saved.empty else {})
    after = {f: float(a) for f, a in amounts.items()}
    house = get_funds().house
    after[house] = after.get(house, 0.0) + float(home_deposit or 0)
    funds = list(after) + [f for f in now if f not in after]
    frame = pd.DataFrame({
        "Fund": funds,
        "Saved now": [now.get(f, 0.0) for f in funds],
        "After rerun": [after.get(f, 0.0) for f in funds],
    })
    frame["Change"] = frame["After rerun"] - frame["Saved now"]
    return frame


def save_default_pcts(plan) -> None:
    pcts = {row.fund: row.pct for row in plan}
    try:
        changed = run_in_transaction(lambda cursor: set_saving_pcts(cursor, pcts))
    except Exception as e:  # the month is saved; only the default failed
        st.session_state["monthly_save_success_message"] += f" The % were NOT saved in Admin: {e}"
        return
    clear_reference_cache()
    if changed:
        st.session_state["monthly_save_success_message"] += " The % are now your default in Admin."


# ─────────────────────────────────────────────
# Page
# ─────────────────────────────────────────────

def monthly_stats_page():
    st.title("Monthly Saving Calculation")
    st.caption("ℹ️ Purpose: calculate monthly saving from earnings deposited into a Chequing "
               "account. Earnings deposited directly into savings, investment, or other "
               "accounts are excluded from this calculation because they are already savings "
               "movements. Use Earning Input for earnings, Expense Input for spending, and "
               "Transactions for account-to-account or fund-to-fund movements.")
    show_month_check()

    if st.session_state.get("monthly_save_success_message"):
        st.success(st.session_state.pop("monthly_save_success_message"))

    goals = financial_goals_form()
    if not goals or not goals.get("goal_date"):
        st.info("Pick the month and the house deposit, then press Calculate.")
        return

    goal_date = goals["goal_date"]
    month = month_pool(goal_date, goals.get("home_deposit"))
    pool, shortfall = month.pool, month.shortfall

    st.write("---")
    st.subheader("Split this month's saving")
    st.caption(f"Saving to split = income ${float(month.income):,.2f} - regular spending "
               f"${float(month.regular_spending):,.2f} - house deposit "
               f"${float(month.home_deposit):,.2f} = **${float(pool):,.2f}**. "
               f"Each fund's % and Adjust order come from {ADMIN_LINK}.")
    plan = plan_from_settings(get_fund_settings())
    month_plan, overrides = split_editor(goal_date, plan)
    problems = check_plan(month_plan)
    # Every fund in the plan stays in the split, 0% included: an Amount by
    # hand works on any of them, and one with no % and no amount just gets $0
    # (2026-12-13) instead of disappearing.
    amounts, split_error = {}, None
    if not problems:
        try:
            amounts = split_by_percent(pool, month_plan, overrides)
        except ValueError as e:
            split_error = str(e)
    for problem in problems + ([split_error] if split_error else []):
        st.error(problem)
    if problems and plan:
        st.caption(f"Change the % above for this month, or set them in {ADMIN_LINK}.")
    flex = flex_fund(month_plan)
    if flex and not problems:
        st.caption(f"**{flex}** (first in Adjust order) takes the rest, so the funds add "
                   "up to the cent.")
    make_default = st.checkbox(
        "Make these % my new default",
        disabled=all(r.pct == p.pct for r, p in zip(month_plan, plan)),
        help="On Save or Rerun, write this month's % back to Admin.",
    )

    if shortfall:
        st.warning(
            f"This month spent ${float(shortfall):,.2f} more than it earned (after the "
            "house deposit). Every saving deposit is $0, and saving it writes a withdrawal "
            f"of ${float(shortfall):,.2f} from the short-month cover fund "
            f"(\"saved from {goal_date.year} {goal_date.month:02d} - adjustment\"): "
            "money taken from earlier savings."
        )
    colours = fund_colours(amounts)
    # The % shown always reflects the real amount, not the % typed in: an
    # Amount by hand updates it automatically (2026-12-13).
    display_saving_kpis(pool, amounts, colours, effective_pcts(amounts, pool))
    st.write(" ")
    st.write(" ")

    can_save = bool(amounts) and not problems and not split_error
    left_col, right_col = st.columns(2)
    with left_col:
        display_spending_breakdown(goal_date, float(month.regular_spending),
                                   float(month.income), float(month.home_deposit))
        st.write(" ")
        st.write(" ")

        label = f"{goal_date.year}-{goal_date.month:02d}"
        already_saved = not fetch_transaction_deposit_check(goal_date.year, goal_date.month).empty
        if not already_saved:
            clicked = st.button("💾 Save Your Results", disabled=not can_save)
            rerun = False
        else:
            st.info(
                f"**{label} is already saved.**\n\n"
                "- Edit income or expenses any time: the split updates by itself (funds "
                "change in Adjust order; the house deposit never changes).\n"
                "- **Rerun Calculation** splits the whole month again with the table above "
                "(today's %), for example after changing the house deposit."
            )
            if amounts:
                st.dataframe(
                    rerun_preview(goal_date, amounts, month.home_deposit).style.format(
                        {c: (lambda v: f"-${-v:,.2f}" if v < 0 else f"${v:,.2f}")
                         for c in ("Saved now", "After rerun", "Change")}),
                    hide_index=True, width="stretch")
            clicked = st.button("🔄 Rerun Calculation", type="primary", key="rerun_btn",
                                disabled=not can_save)
            rerun = True
        if clicked:
            if save_month(goal_date, amounts, month.home_deposit, shortfall, rerun=rerun):
                st.session_state["monthly_save_success_message"] = (
                    f"✅ Saving records for {label} "
                    f"{'updated' if rerun else 'saved'} in the transaction database.")
                if make_default:
                    save_default_pcts(month_plan)
                st.session_state.pop("financial_goals_data", None)
                st.rerun()
            else:
                st.error(("Rerun" if rerun else "Save") + " failed. Please check the errors above.")

    with right_col:
        display_month_dollar_chart(goal_date, float(month.income), float(month.home_deposit),
                                   float(month.regular_spending), amounts)


if __name__ == "__main__":
    monthly_stats_page()
