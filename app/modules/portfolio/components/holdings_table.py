"""Dashboard holdings table: how each holding is doing. Two sets of columns:
Performance (your holdings) and P/E and buy prices (+ the watch list). The only
colours are gains green, losses red; what to buy today is in Today's report."""
import pandas as pd  # type: ignore
import streamlit as st  # type: ignore

from utils.portfolio_allocation import (BUY_MORE, EPS_WEAK, FAIL, FILTER_COLUMNS, KINDS,
                                        NO_SIGNAL, OVER_CAP, PASS, PERFORMANCE_VIEW,
                                        PRICES_VIEW, action_group, filter_and_sort_holdings,
                                        filter_values, sorts_for_view, view_rows)
from utils.formatting import money

GAIN_COLOR = "color: #2ecc71; font-weight: 600"
LOSS_COLOR = "color: #e74c3c; font-weight: 600"

GAIN = "Potential gain / loss (CAD)"
GAIN_PCT = "Gain / loss %"
PINNED = ("Ticker", GAIN, GAIN_PCT)


def _money(x) -> str:
    return money(x) if pd.notna(x) else "—"


def _signed_money(x) -> str:
    if pd.isna(x):
        return "—"
    return ("+" if x >= 0 else "−") + f"${abs(x):,.2f}"


def _signed_pct(x) -> str:
    return f"{x:+.2f}%" if pd.notna(x) else "—"


def _price(x, blank: str = "—") -> str:
    return f"${x:,.2f}" if pd.notna(x) else blank


def display_holdings_table(df: pd.DataFrame, legend=None):
    """df: holdings + watch list with add_dip_signals() (+ add_class_gap)
    columns. legend: draws the meaning of the actions (P/E and buy prices)."""
    view = st.segmented_control("Columns", [PERFORMANCE_VIEW, PRICES_VIEW],
                                default=PERFORMANCE_VIEW, key="holdings_view",
                                ) or PERFORMANCE_VIEW
    if view == PRICES_VIEW:
        st.markdown("Each ETF and stock you hold **plus your watch list**: is it cheap, and at "
                    "what price would you buy? What to buy today is in 📬 Today's report.")
        if legend is not None:
            legend()
    else:
        st.markdown("How each holding is doing against the price you paid.")
    rows = view_rows(df, view)
    if rows.empty:
        st.info("No holdings to display.")
        return

    data = _filter_sort_controls(rows, view)
    if data.empty:
        st.info("No holdings match these filters.")
        return
    if view == PERFORMANCE_VIEW:
        _performance_line(data)
    show = pd.DataFrame({
        "Ticker": data["ticker"],
        GAIN: data["gain_cad"].map(_signed_money),
        GAIN_PCT: data["gain_pct"].map(_signed_pct),
        **(_price_columns(data) if view == PRICES_VIEW else _performance_columns(data)),
    }).reset_index(drop=True)
    gains = data["gain_cad"].tolist()

    def _style(row):
        styles = [""] * len(row)
        gain = gains[row.name]
        if pd.notna(gain) and gain != 0:
            tone = GAIN_COLOR if gain > 0 else LOSS_COLOR
            styles[row.index.get_loc(GAIN)] = tone
            styles[row.index.get_loc(GAIN_PCT)] = tone
        return styles

    styled = show.style.apply(_style, axis=1)
    if "Units / amount" in show:
        styled = styled.format({"Units / amount": "{:,.4f}"}, na_rep="—")
    st.dataframe(styled, hide_index=True, use_container_width=True,
                 column_config=_column_config())


def _performance_columns(data: pd.DataFrame) -> dict:
    return {
        "Market value (CAD)": data["market_value_cad"].map(_money),
        "Book value (CAD)": data["book_value_cad"].map(_money),
        "Price": data["current_price"].map(lambda x: _price(x, "No price yet")),
        "Avg book price": data["avg_book_price"].map(_price),
        "52-wk high": data["high_52w"].map(_price),
        "From 52-wk high": data["from_high_pct"].map(_signed_pct),
        "% of fund": data["fund_share_pct"].map(lambda x: f"{x:.2f}%" if pd.notna(x) else "—"),
        "Fund": data["fund_category"].fillna("(No fund)"),
        "Account": data["account_name"],
        "Asset class": data["asset_class"].fillna("(Not set)"),
        "Units / amount": data["units"],
        "Type": _type_labels(data),
        "Currency": data["currency"],
    }


def _price_columns(data: pd.DataFrame) -> dict:
    def number(name):
        return _col(data, name).map(lambda x: f"{x:,.2f}" if pd.notna(x) else "—")

    return {
        "Price": data["current_price"].map(lambda x: _price(x, "No price yet")),
        "Buy below": _col(data, "buy_below").map(_price),
        "Next level": [f"{b:g}% below ${p:,.2f}" if pd.notna(p) and pd.notna(b) else "—"
                       for p, b in zip(_col(data, "next_below"), _col(data, "next_buy_pct"))],
        "Action": data["dip_action"].replace("", "—"),
        "P/E now": [f"{p:,.1f} ({basis})" if pd.notna(p) else "—"
                    for p, basis in zip(_col(data, "pe_now"), _col(data, "pe_basis", ""))],
        "Normal P/E": _col(data, "normal_pe_used").map(
            lambda x: f"{x:,.1f}" if pd.notna(x) else "—"),
        "P/E vs normal": _col(data, "pe_vs_normal_pct").map(_signed_pct),
        "52-wk high": data["high_52w"].map(_price),
        "From 52-wk high": data["from_high_pct"].map(_signed_pct),
        "Quality (stocks)": _check_labels(data),
        "EPS (12 mo)": number("eps_trailing"),
        "Fwd EPS": number("eps_forward"),
        "EPS growth": _col(data, "eps_growth_pct").map(_signed_pct),
        "Fund": data["fund_category"].fillna("(No fund)"),
        "Asset class": data["asset_class"].fillna("(Not set)"),
        "Account": data["account_name"],
    }


def _col(data: pd.DataFrame, name: str, fill=float("nan")) -> pd.Series:
    """A column, or a blank one when older data has none."""
    if name in data.columns:
        return data[name]
    return pd.Series(fill, index=data.index, dtype="object" if fill is None else "float64")


def _check_labels(data: pd.DataFrame) -> pd.Series:
    """✓ / ✗ / ? + the reason, for stocks; — for ETFs and cash."""
    marks = {PASS: "✓ ", FAIL: "✗ ", "unknown": "? ", "manual": "⚠ "}
    notes = _col(data, "quality_note", "").fillna("")
    status = _col(data, "quality", None)
    return pd.Series([f"{marks.get(s, '')}{n}".strip() or "—"
                      for s, n in zip(status, notes)], index=data.index)


def _type_labels(data: pd.DataFrame) -> pd.Series:
    """Asset type; account-cash rows say they are live from Current Saving."""
    if "is_auto" not in data.columns:
        return data["asset_type"]
    auto = data["is_auto"].fillna(False).astype(bool)
    return data["asset_type"].where(~auto, "Cash · live from Current Saving")


def _column_config() -> dict:
    """Pin ticker + gain so they stay visible when scrolling right (older
    Streamlit without `pinned`: same order, not pinned)."""
    config = {}
    for name in PINNED:
        try:
            config[name] = st.column_config.TextColumn(name, pinned=True)
        except TypeError:
            config[name] = st.column_config.TextColumn(name)
    return config


def _performance_line(data: pd.DataFrame) -> None:
    """Best / worst performer (gain %) of the holdings shown."""
    ranked = data[data["gain_pct"].notna() & (data["asset_type"] != "Cash")]
    if ranked.empty:
        return
    pct = pd.to_numeric(ranked["gain_pct"])
    best, worst = ranked.loc[pct.idxmax()], ranked.loc[pct.idxmin()]
    line = f"Best: **{best['ticker']}** {best['gain_pct']:+.2f}%"
    if worst["ticker"] != best["ticker"]:
        line += f" · Worst: **{worst['ticker']}** {worst['gain_pct']:+.2f}%"
    st.markdown(line)


def _filter_sort_controls(df: pd.DataFrame, view: str) -> pd.DataFrame:
    """Filters + sort, applied to the raw numbers before formatting so money
    and % sort as numbers. The Action filter comes with the Action column."""
    with st.container(border=True):
        kind = st.radio("Show", list(KINDS), horizontal=True, key="holdings_kind",
                        help="All, only ETFs, or only individual stocks.")
        cols = st.columns(len(FILTER_COLUMNS) + (view == PRICES_VIEW))
        filters = {}
        for col, label in zip(cols, FILTER_COLUMNS):
            filters[label] = col.multiselect(label, filter_values(df, label), placeholder="All",
                                             key=f"holdings_filter_{label}_{view}")
        actions = []
        if view == PRICES_VIEW:
            groups = sorted(set(df.apply(action_group, axis=1)),
                            key=lambda g: (g == NO_SIGNAL, g == "Hold", g == OVER_CAP,
                                           g == EPS_WEAK, g != BUY_MORE, g))
            actions = cols[-1].multiselect("Action", groups, placeholder="All",
                                           key="holdings_filter_action")
        sort_col, under_col, rev_col = st.columns([3, 1, 1])
        sort_label = sort_col.selectbox("Sort by", sorts_for_view(view),
                                        key=f"holdings_sort_{view}")
        under_col.markdown("<div style='height: 1.8rem'></div>", unsafe_allow_html=True)
        under = under_col.toggle("Only under target", key="holdings_filter_under",
                                 help="Only holdings whose asset class is below its "
                                      "target % in that fund.")
        rev_col.markdown("<div style='height: 1.8rem'></div>", unsafe_allow_html=True)
        reverse = rev_col.toggle("Reverse order", key="holdings_sort_reverse")
    out = filter_and_sort_holdings(df, filters, actions, sort_label, reverse, under, kind)
    if len(out) != len(df):
        st.markdown(f"Showing **{len(out)}** of {len(df)} rows.")
    return out
