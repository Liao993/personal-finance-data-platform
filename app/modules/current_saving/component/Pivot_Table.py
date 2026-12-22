import streamlit as st # type: ignore
import pandas as pd # type: ignore
from utils.funds import (
    FUND_TYPES, SPENT_INTO_TYPES, TYPE_LABELS, FundSetting, display_order_names,
    get_fund_settings,
)
from utils.reference_data import (
    get_default_spending_account,
    get_summary_accounts,
)
from utils.css import apply_pivot_table_style
from modules.monthly_stats.calculation.saving_formula import to_cents


LABEL_COLUMN = "Fund"
OTHER_ACCOUNTS = "Other accounts (not in summary)"
# Shown after the savings total: not savings (MONEY_RULES.md). House deposits
# go to the default spending account now (2026-12-13), so the House fund
# is left out of this table entirely, not just the Total.
NOT_SAVINGS_NOTES = {
    "loans": "owed to you",
}


def summary_account_order(accounts: list[tuple[str, str]], first: str | None) -> list[tuple[str, str]]:
    """The default spending (chequing) account first, the rest as given (A to Z)."""
    return sorted(accounts, key=lambda item: item[0] != first)


def not_savings_label(name: str, fund_type: str) -> str:
    return f"{name} ({NOT_SAVINGS_NOTES[fund_type]})"


def build_pivot_table(data: pd.DataFrame, settings: list[FundSetting] | None = None) -> pd.DataFrame:
    """Balances: one row per fund (Display order), one column per account.

    Saving funds come first, then "Total" (your savings). Loans out follows
    below the total with a note: it is shown, but it is not savings
    (MONEY_RULES.md). House is left out entirely: its deposits go to the
    default spending account, so it has no balance of its own to show. Which
    accounts show and their labels come from the accounts table
    (Admin > Categories & accounts > Accounts).
    """
    # Add up exact cents (Decimal), never floats, so a balance can't drift
    # by a fraction of a cent. A -0.01 here is a real one-cent residue in
    # the stored rows (sql/queries/14_cent_residue_check.sql finds it).
    settings = get_fund_settings() if settings is None else settings
    data = data.copy()
    data["amount"] = data["amount"].map(to_cents)
    pivot_df = pd.pivot_table(
        data,
        values="amount",
        index="fund_category",
        columns="account_name",
        aggfunc="sum",
        fill_value=0,
    )
    accounts = summary_account_order(get_summary_accounts(), get_default_spending_account())
    shown = [name for name, _ in accounts]
    # Money in accounts hidden from the summary (or inactive, or not in the
    # accounts list) still belongs to its fund: one extra column keeps every
    # fund's total equal to its real balance (Historical Stats, All years).
    hidden = pivot_df.loc[:, ~pivot_df.columns.isin(shown)].sum(axis=1)
    pivot_df = pivot_df.reindex(columns=shown, fill_value=0)
    pivot_df[OTHER_ACCOUNTS] = hidden.reindex(pivot_df.index, fill_value=0)

    types = {s.name: s.fund_type for s in settings}
    order = display_order_names(settings)
    order += sorted(f for f in pivot_df.index if f not in order)  # funds not in the list
    pivot_df = pivot_df.reindex(order, fill_value=0)
    pivot_df = pivot_df.rename(columns=dict(accounts))  # OTHER_ACCOUNTS keeps its name
    pivot_df.columns.name = None
    # Leave out accounts and funds that hold nothing, so the table fits.
    pivot_df = pivot_df.loc[(pivot_df != 0).any(axis=1), (pivot_df != 0).any(axis=0)]
    pivot_df["Total"] = pivot_df.sum(axis=1)

    # House is left out of the table entirely (2026-12-13); only Loans out
    # still shows, below the Total.
    pivot_df = pivot_df[[types.get(f, "other") != "house" for f in pivot_df.index]]
    is_saving = [types.get(f, "other") not in SPENT_INTO_TYPES for f in pivot_df.index]
    saving = pivot_df[is_saving]
    others = pivot_df[[not s for s in is_saving]]
    saving.loc["Total"] = saving.sum(axis=0) if len(saving) else 0
    others = others.rename(index={f: not_savings_label(f, types[f]) for f in others.index})
    table = pd.concat([saving, others])
    table.index.name = LABEL_COLUMN
    return table.reset_index()


def type_totals(data: pd.DataFrame, settings: list[FundSetting] | None = None) -> dict:
    """Each saving fund type's total balance (House and Loans out left out,
    same rule as the Total row): {type: amount}, in FUND_TYPES order, types
    with no fund or $0 left out."""
    settings = get_fund_settings() if settings is None else settings
    types = {s.name: s.fund_type for s in settings}
    amounts = data.copy()
    amounts["amount"] = amounts["amount"].map(to_cents)
    per_fund = amounts.groupby("fund_category")["amount"].sum()
    totals: dict[str, object] = {}
    for fund, amount in per_fund.items():
        fund_type = types.get(fund, "other")
        if fund_type in SPENT_INTO_TYPES:
            continue
        totals[fund_type] = totals.get(fund_type, to_cents(0)) + amount
    return {t: totals[t] for t in FUND_TYPES if totals.get(t)}


def negative_cells(table: pd.DataFrame) -> list[str]:
    """'Fund / Account: -0.01' for every fund and account below 0
    (a fund can't hold less than nothing in an account)."""
    # Savings rows only (above Total): House and Loans out rows below it hold
    # moves in and out, not money kept in one account.
    labels = list(table[LABEL_COLUMN])
    end = labels.index("Total") if "Total" in labels else len(labels)
    body = table.iloc[:end].set_index(LABEL_COLUMN)
    body = body.drop(columns=["Total"], errors="ignore")
    return [f"{fund} / {account}: {value:,.2f}"
            for fund, row in body.iterrows()
            for account, value in row.items() if value < 0]


# Notes on this page in body size, not small grey captions (Stage 1).
NOTE_CSS = """
<style>
[class*="st-key-current_saving_notes"] p, [class*="st-key-current_saving_notes"] li {
    font-size: 1.1rem; }
</style>
"""


def Pivot_Table(data):
    pivot_df = build_pivot_table(data)

    # --- Apply Styling for Total Row and Column ---
    money_columns = [c for c in pivot_df.columns if c != LABEL_COLUMN]
    styled_df = apply_pivot_table_style(pivot_df).format("{:,.2f}", subset=money_columns)

    below_zero = negative_cells(pivot_df)
    if below_zero:
        st.warning(
            "Below $0 (a fund can't hold less than nothing in an account): "
            + "; ".join(below_zero)
            + ". Usually a cent left over by rounding or a typo in one row: run "
            "sql/queries/14_cent_residue_check.sql to find it."
        )

    st.markdown(NOTE_CSS, unsafe_allow_html=True)
    with st.container(key="current_saving_notes"):
        st.markdown(
            "- **Total** = your savings. **Loans out** shows below it and is not "
            "savings: money people owe you.\n"
            "- House is not shown here: its deposits go to your default spending "
            "account.\n"
            "- Funds go down in their Display order (**Admin > Categories & accounts > "
            "Funds**); short account labels: **Admin > Accounts**, column 'Label in "
            "summary'."
        )
    st.dataframe(styled_df, use_container_width=True, hide_index=True,
                 column_config={LABEL_COLUMN: st.column_config.TextColumn(width="medium")})

    totals = type_totals(data)
    if totals:
        st.write(" ")
        cols = st.columns(len(totals))
        for col, (fund_type, amount) in zip(cols, totals.items()):
            col.markdown(
                f"<p style='font-size: 18px; color: #a0a0a0; margin-bottom: 0;'>"
                f"{TYPE_LABELS[fund_type]}</p>"
                f"<p style='font-size: 32px; font-weight: 700; margin-top: 0;'>"
                f"${float(amount):,.2f}</p>",
                unsafe_allow_html=True,
            )
