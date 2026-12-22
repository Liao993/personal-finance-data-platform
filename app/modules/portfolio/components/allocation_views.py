"""Dashboard views: each fund's actual vs target allocation, and the mix of
each account. All by today's market value in CAD."""
import pandas as pd  # type: ignore
import plotly.graph_objects as go  # type: ignore
import streamlit as st  # type: ignore

from utils.constants import ACCOUNT_TYPES
from utils.portfolio_allocation import (
    DRIFT_POINTS, NO_ACCOUNT_TYPE, NO_CLASS, NO_FUND, account_mix, account_mix_columns,
    fund_allocation, gain_summary,
)
from utils.formatting import money

TARGET_COLOR = "#7f8c8d"
ACTUAL_COLOR = "#00ab41"
OVER_COLOR = "rgba(231, 76, 60, 0.25)"
UNDER_COLOR = "rgba(52, 152, 219, 0.25)"
TOTAL_STYLE = "background-color: rgba(243, 156, 18, 0.22); font-weight: 700"
TOTAL_LABEL = "Total"
FUND_PICK_KEY = "portfolio_dashboard_fund"
GROUP_PICK_KEY = "portfolio_by_account_group"
BY_TYPE = "Account type"
BY_ACCOUNT = "Each account"


def _money(value: float) -> str:
    return money(value)


def _trade(value: float) -> str:
    if abs(value) < 0.005:
        return "—"
    return f"Buy {_money(value)}" if value > 0 else f"Sell {_money(-value)}"


# Cards like Historical Stats: bordered, bigger value, short bullet lines.
KPI_CSS = """
<style>
[class*="st-key-portfolio_kpis"] [data-testid="stMetricValue"] { font-size: 1.75rem; }
[class*="st-key-portfolio_kpis"] [data-testid="stMetricLabel"] p {
    font-size: 1.05rem; white-space: nowrap; }
[class*="st-key-portfolio_kpis"] [data-testid="stMarkdownContainer"] li {
    font-size: 0.95rem; margin-bottom: 0.1rem; }
[class*="st-key-portfolio_kpis"] [data-testid="stMarkdownContainer"] ul {
    padding-left: 1.1rem; margin-bottom: 0; }
[class*="st-key-portfolio_gain_up"] [data-testid="stMetricValue"] { color: #2ecc71; }
[class*="st-key-portfolio_gain_down"] [data-testid="stMetricValue"] { color: #e74c3c; }
</style>
"""

GAIN_HELP = (
    "Potential gain / loss = market value − book cost (average book price × units), "
    "if you sold today. Only holdings with a book price; cash = its amount. "
    "Dividends are not included. USD holdings use today's USD→CAD rate, so "
    "their number is approximate."
)


def _signed_money(value: float) -> str:
    return f"+{_money(value)}" if value >= 0 else f"−{_money(-value)}"


def _bullets(lines: list[str]) -> str:
    return "\n".join(f"- {line}" for line in lines if line)


def _tone(value: float, text: str) -> str:
    """Gain green, loss red (Streamlit markdown colours); zero stays plain."""
    if value > 0:
        return f":green[{text}]"
    if value < 0:
        return f":red[{text}]"
    return text


def _card(col, title: str, value: str, lines: list[str], delta=None,
          help_text: str | None = None, key: str | None = None) -> None:
    with col.container(border=True, height="stretch", key=key):
        st.metric(title, value, delta=delta, help=help_text)
        if lines:
            st.markdown(_bullets(lines))


def _gain_text(g: dict) -> str:
    if not g["book"]:
        return "gain / loss: add book prices"
    return "gain / loss " + _tone(g["gain"], f"{_signed_money(g['gain'])} ({g['pct']:+.2f}%)")


def _gain_key(gain: float) -> str | None:
    if gain > 0:
        return "portfolio_gain_up"
    if gain < 0:
        return "portfolio_gain_down"
    return None


def portfolio_kpis(holdings: pd.DataFrame, fund_order: list[str]) -> None:
    """Row 1: total + one card per fund. Row 2: book cost and potential gain."""
    if holdings.empty:
        st.info("No holdings yet. Add one in ⚙️ Manage Holdings.")
        return
    st.markdown(KPI_CSS, unsafe_allow_html=True)
    values = holdings.assign(fund=holdings["fund_category"].fillna(NO_FUND))
    by_fund = values.groupby("fund")["market_value_cad"].sum()
    total = float(by_fund.sum())
    funds = [f for f in fund_order if f in by_fund.index]
    funds += sorted(f for f in by_fund.index if f not in funds)

    cols = st.container(key="portfolio_kpis_0").columns(len(funds) + 1)
    _card(cols[0], "Total market value", _money(total),
          [f"{len(holdings)} holding(s), in CAD", _gain_text(gain_summary(holdings))])
    for col, fund in zip(cols[1:], funds):
        share = by_fund[fund] / total * 100 if total else 0
        _card(col, fund, _money(by_fund[fund]),
              [f"{share:.2f}% of total", _gain_text(gain_summary(values[values["fund"] == fund]))])

    g = gain_summary(holdings)
    cols = st.container(key="portfolio_kpis_1").columns(3)
    _card(cols[0], "Book cost", _money(g["book"]),
          ["what you paid (average book price × units)"])
    _card(cols[1], "Potential gain / loss", _signed_money(g["gain"]),
          ["if you sold everything today", "dividends not included"],
          delta=f"{g['pct']:+.2f}%" if g["book"] else None, help_text=GAIN_HELP,
          key=_gain_key(g["gain"]))
    _card(cols[2], "Holdings without book price", f"{g['missing']}",
          ["left out of gain / loss", "add them in ⚙️ Manage Holdings"])

    # Data notices folded into one closed line, so the top stays KPI cards.
    notes = []
    missing = holdings["market_value_cad"].isna().sum()
    if missing:
        notes.append(f"{missing} holding(s) have no price or USD→CAD rate yet and are "
                     "left out: click 🔄 Fetch Live Prices.")
    auto = (holdings["is_auto"].fillna(False).astype(bool) if "is_auto" in holdings.columns
            else pd.Series(False, index=holdings.index))
    no_class = (holdings["asset_class"].isna() & ~auto).sum()
    if no_class:
        notes.append(f"{no_class} holding(s) have no asset class: set it in "
                     "⚙️ Manage Holdings (they show as (Not set)).")
    if (holdings["asset_class"].isna() & auto).any():
        notes.append("Account cash rows have no asset class: on 🎯 Investment Strategy > "
                     "📋 Asset classes, tick **Account cash** on your cash class.")
    negative = holdings[auto & (holdings["units"].astype(float) < 0)]
    if not negative.empty:
        names = ", ".join(f"{r.fund_category} in {r.account_name}"
                          for r in negative.itertuples())
        notes.append(f"Below $0 on Current Saving, so the CASH row is negative: {names}.")
    if notes:
        with st.expander(f"⚠️ {len(notes)} data notice(s)", expanded=False):
            st.markdown("\n".join(f"- {n}" for n in notes))


def _gain_line(holdings: pd.DataFrame) -> str:
    g = gain_summary(holdings)
    if not g["book"]:
        return "Potential gain / loss: add average book prices in ⚙️ Manage Holdings to see it."
    return (f"Book cost {_money(g['book'])} · potential gain / loss "
            + _tone(g["gain"], f"**{_signed_money(g['gain'])} ({g['pct']:+.2f}%)**"))


def _fund_chart(rows: pd.DataFrame, key: str) -> None:
    labels = rows["asset_class"].tolist()
    fig = go.Figure()
    fig.add_bar(y=labels, x=rows["target_pct"], name="Target %", orientation="h",
                marker_color=TARGET_COLOR,
                text=[f"{v:.2f}%" for v in rows["target_pct"]], textposition="outside")
    fig.add_bar(y=labels, x=rows["actual_pct"], name="Actual %", orientation="h",
                marker_color=ACTUAL_COLOR,
                text=[f"{v:.2f}%" for v in rows["actual_pct"]], textposition="outside")
    top = max(rows["target_pct"].max(), rows["actual_pct"].max(), 10)
    fig.update_layout(
        barmode="group", height=80 + 60 * len(labels),
        margin=dict(l=10, r=10, t=10, b=10),
        xaxis=dict(range=[0, top * 1.25], ticksuffix="%"),
        yaxis=dict(autorange="reversed"),
        legend=dict(orientation="h", yanchor="bottom", y=1.0, x=0),
    )
    st.plotly_chart(fig, use_container_width=True, key=key)


def _row_style(asset_class: str, gap: float) -> str:
    if asset_class == TOTAL_LABEL:
        return TOTAL_STYLE
    if gap >= DRIFT_POINTS:
        return f"background-color: {OVER_COLOR}"
    if gap <= -DRIFT_POINTS:
        return f"background-color: {UNDER_COLOR}"
    return ""


def _fund_table(rows: pd.DataFrame) -> None:
    # No strategy yet: no gap and no Buy / Sell (not "sell everything").
    planned = rows["target_pct"].sum() > 0
    gaps = (rows["gap_pts"].tolist() if planned else [0.0] * len(rows)) + [0.0]
    table = pd.DataFrame({
        "Asset class": rows["asset_class"].tolist() + [TOTAL_LABEL],
        "Market value (CAD)": rows["value"].tolist() + [rows["value"].sum()],
        "Actual %": rows["actual_pct"].tolist() + [rows["actual_pct"].sum()],
        "Target %": rows["target_pct"].tolist() + [rows["target_pct"].sum()],
        # Text, so the Total row can stay empty.
        "Gap (pts)": ([f"{g:+.2f}" for g in rows["gap_pts"]] if planned
                      else ["—"] * len(rows)) + [""],
        "To reach target": (rows["to_trade"].map(_trade).tolist() if planned
                            else ["—"] * len(rows)) + [""],
    })
    styles = [_row_style(c, g) for c, g in zip(table["Asset class"], gaps)]
    styled = table.style.apply(
        lambda row: [styles[row.name]] * len(row), axis=1
    ).format({"Market value (CAD)": _money, "Actual %": "{:.2f}%", "Target %": "{:.2f}%"})
    st.dataframe(styled, hide_index=True, use_container_width=True)


def by_fund_view(holdings: pd.DataFrame, targets: pd.DataFrame,
                 class_order: list[str], fund_order: list[str]) -> None:
    st.subheader("By fund: actual vs target")
    st.markdown(
        "- Each fund is its own 100%, by today's market value (not by deposits).\n"
        f"- **Gap** = actual − target in % points: {DRIFT_POINTS:.0f}+ points over "
        "target is red, under target blue.\n"
        "- **To reach target** = how much to buy or sell in that class to land on "
        "target with today's fund value."
    )
    allocation = fund_allocation(holdings, targets, class_order, fund_order)
    if allocation.empty:
        st.info("No priced holdings or targets yet.")
        return
    funds = list(dict.fromkeys(allocation["fund"]))
    values = allocation.groupby("fund")["value"].sum()
    fund = st.selectbox(
        "Fund", funds, key=FUND_PICK_KEY,
        format_func=lambda f: f"{f}  ·  {_money(values[f])}",
    )
    rows = allocation[allocation["fund"] == fund]
    total = rows["value"].sum()
    target_sum = rows["target_pct"].sum()
    st.markdown(f"#### {fund} · {_money(total)}")
    in_fund = holdings[holdings["fund_category"].fillna(NO_FUND) == fund]
    st.markdown(_gain_line(in_fund))
    if fund == NO_FUND:
        st.info("Holdings with no fund: set their fund in ⚙️ Manage Holdings.")
    elif target_sum == 0:
        st.info("No target % for this fund yet: set them in 🎯 Investment Strategy.")
    elif abs(target_sum - 100) > 0.005:
        st.warning(f"This fund's targets add up to {target_sum:.2f}%, not 100%: "
                   "fix them in 🎯 Investment Strategy.")
    if total == 0:
        st.info("No holdings in this fund yet: everything is still to buy.")
    drift = rows[(rows["gap_pts"].abs() >= DRIFT_POINTS) & (target_sum > 0)]
    if not drift.empty and fund != NO_FUND:
        names = ", ".join(f"{r.asset_class} ({r.gap_pts:+.2f})" for r in drift.itertuples())
        st.markdown(f"⚠️ Off target by {DRIFT_POINTS:.0f}+ points: {names}")
    left, right = st.columns([2, 3])
    with left:
        _fund_chart(rows, key=f"portfolio_fund_chart_{fund}")
    with right:
        _fund_table(rows)


def _shade(pct: float) -> str:
    """Green, stronger for a bigger share; readable in dark and light theme."""
    return f"background-color: rgba(0, 171, 65, {pct / 100 * 0.6:.2f})" if pct else ""


def _mix_table(mix: pd.DataFrame, label: str) -> None:
    """Funds / asset classes as rows, one column per account (header shows its
    market value), Total row at the bottom = 100%."""
    table = account_mix_columns(mix, TOTAL_LABEL)
    headers = {a: f"{a} · {_money(v)}" for a, v in mix["Value"].items()}
    table = table.rename(columns=headers)
    table.index.name = label
    table = table.reset_index()
    accounts = list(headers.values())
    last = len(table) - 1
    styled = table.style.format({c: "{:.2f}%" for c in accounts}).map(
        _shade, subset=pd.IndexSlice[: last - 1, accounts]
    ).apply(lambda row: [TOTAL_STYLE if row.name == last else ""] * len(row), axis=1)
    st.dataframe(styled, hide_index=True, use_container_width=True)


def by_account_view(holdings: pd.DataFrame, class_order: list[str],
                    fund_order: list[str]) -> None:
    st.subheader("By account")
    st.markdown(
        "For reference: one account can hold money of several funds, so these "
        "tables show where things sit, not a plan. Targets are set per fund."
    )
    picked = st.segmented_control(
        "Columns", [BY_TYPE, BY_ACCOUNT], default=BY_TYPE, key=GROUP_PICK_KEY,
        help="Account type = accounts added up into Cash, Non-registered, TFSA and "
             "RRSP (the Type set on Admin > Categories & accounts > Accounts). "
             "Each account = one column per account. Both tables below follow it.",
    ) or BY_TYPE
    group = "account_type" if picked == BY_TYPE else "account"
    word = "account type" if group == "account_type" else "account"

    def mix(by: str, order: list[str]) -> pd.DataFrame:
        return account_mix(holdings, by, order, group=group, group_order=ACCOUNT_TYPES)

    funds = mix("fund", fund_order)
    if funds.empty:
        st.info("No priced holdings yet.")
        return
    if group == "account_type" and NO_ACCOUNT_TYPE in funds.index:
        st.info(f"{NO_ACCOUNT_TYPE} = accounts with no Type yet: set it on Admin > "
                "Categories & accounts > Accounts.")
    with st.container(border=True):
        st.markdown(f"##### Funds in each {word}")
        st.markdown(f"Share of each {word}'s market value per fund: each column adds "
                    "up to 100% in the Total row.")
        _mix_table(funds, "Fund")
    with st.container(border=True):
        st.markdown(f"##### Asset classes in each {word}")
        st.markdown(
            f"Share of each {word}'s market value per asset class (each column adds "
            "up to 100% in the Total row), "
            f"e.g. whether bonds or US holdings sit in the RRSP. {NO_CLASS} = "
            "holdings with no asset class yet."
        )
        _mix_table(mix("asset_class", class_order), "Asset class")
