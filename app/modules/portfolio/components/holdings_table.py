"""Dashboard holdings table: Action (dip-buy step / EPS rule), EPS check,
Gain / loss, Gain %, then the details. Colours: step rows by depth, gains green, losses red."""
import pandas as pd  # type: ignore
import streamlit as st  # type: ignore

from utils.portfolio_allocation import (BUY_MORE, EPS_WEAK, FAIL, FILTER_COLUMNS,
                                        HOLDING_SORTS, KINDS, NO_SIGNAL, OVER_CAP, PASS,
                                        action_group, filter_and_sort_holdings,
                                        filter_values)
from utils.formatting import money

# Step 1, 2, 3, 4+ (deeper = stronger colour).
STEP_COLORS = ["rgba(241, 196, 15, 0.35)", "rgba(230, 126, 34, 0.40)",
               "rgba(231, 76, 60, 0.45)", "rgba(192, 57, 43, 0.70)"]
GAIN_COLOR = "color: #2ecc71; font-weight: 600"
LOSS_COLOR = "color: #e74c3c; font-weight: 600"

ACTION = "Action"
GAIN = "Potential gain / loss (CAD)"
GAIN_PCT = "Gain / loss %"
FROM_HIGH = "From 52-wk high"
FROM_BOOK = "From avg book"
FUND_SHARE = "% of fund"
OVER_CAP_STYLE = "background-color: rgba(52, 152, 219, 0.35); font-weight: 700"
WEAK_STYLE = "background-color: rgba(149, 165, 166, 0.35); font-weight: 700"
NEAR_STYLE = "background-color: rgba(241, 196, 15, 0.25); font-weight: 700"
CHECK = "Quality (stocks)"
PE_VS = "P/E vs normal"
BUY_BELOW = "Buy below"


def step_color(step) -> str:
    if step is None or pd.isna(step):
        return ""
    return STEP_COLORS[min(int(step), len(STEP_COLORS)) - 1]


def _money(x) -> str:
    return money(x) if pd.notna(x) else "—"


def _signed_money(x) -> str:
    if pd.isna(x):
        return "—"
    return ("+" if x >= 0 else "−") + f"${abs(x):,.2f}"


def _signed_pct(x) -> str:
    return f"{x:+.2f}%" if pd.notna(x) else "—"


def display_holdings_table(df: pd.DataFrame, allocation: pd.DataFrame | None = None):
    """df: holdings with add_dip_signals() (+ add_class_gap) columns. The same
    filters drive "Top 3 to watch" and the table."""
    if df.empty:
        st.info("No holdings to display.")
        return

    data = _filter_sort_controls(df)
    if data.empty:
        st.info("No holdings match these filters.")
        return
    _performance_line(data)
    if allocation is not None:
        from modules.portfolio.components.dip_signals import top_watch_box
        top_watch_box(data, allocation)
    # Decision + performance columns first (2026-12-15); the four on the
    # left stay pinned while scrolling right; reference details last.
    show = pd.DataFrame({
        ACTION: data["dip_action"].replace("", "—"),
        CHECK: _check_labels(data),
        GAIN: data["gain_cad"].map(_signed_money),
        GAIN_PCT: data["gain_pct"].map(_signed_pct),
        "Ticker": data["ticker"],
        "Fund": data["fund_category"].fillna("(No fund)"),
        "Price": data["current_price"].map(lambda x: f"${x:,.2f}" if pd.notna(x) else "No price yet"),
        BUY_BELOW: _col(data, "buy_below").map(lambda x: f"${x:,.2f}" if pd.notna(x) else "—"),
        "Next level": [f"{b:g}% below ${p:,.2f}" if pd.notna(p) and pd.notna(b) else "—"
                       for p, b in zip(_col(data, "next_below"), _col(data, "next_buy_pct"))],
        "P/E now": [f"{p:,.1f} ({basis})" if pd.notna(p) else "—"
                    for p, basis in zip(_col(data, "pe_now"), _col(data, "pe_basis", ""))],
        "Normal P/E": _col(data, "normal_pe_used").map(lambda x: f"{x:,.1f}" if pd.notna(x) else "—"),
        PE_VS: _col(data, "pe_vs_normal_pct").map(_signed_pct),
        "52-wk high": data["high_52w"].map(lambda x: f"${x:,.2f}" if pd.notna(x) else "—"),
        FROM_HIGH: data["from_high_pct"].map(_signed_pct),
        "Avg book price": data["avg_book_price"].map(lambda x: f"${x:,.2f}" if pd.notna(x) else "—"),
        FROM_BOOK: data["from_book_pct"].map(_signed_pct),
        FUND_SHARE: data["fund_share_pct"].map(lambda x: f"{x:.2f}%" if pd.notna(x) else "—"),
        "EPS (12 mo)": _col(data, "eps_trailing").map(lambda x: f"{x:,.2f}" if pd.notna(x) else "—"),
        "Fwd EPS": _col(data, "eps_forward").map(lambda x: f"{x:,.2f}" if pd.notna(x) else "—"),
        "EPS growth": _col(data, "eps_growth_pct").map(_signed_pct),
        "Market value (CAD)": data["market_value_cad"].map(_money),
        "Book value (CAD)": data["book_value_cad"].map(_money),
        "Account": data["account_name"],
        "Asset class": data["asset_class"].fillna("(Not set)"),
        "Units / amount": data["units"],
        "Type": _type_labels(data),
        "Currency": data["currency"],
    }).reset_index(drop=True)
    steps = data["dip_step"].tolist()
    over = data["over_cap"].fillna(False).astype(bool).tolist()
    is_stock = (data["asset_type"] == "Stock").tolist()
    gains = data["gain_cad"].tolist()
    weak = _col(data, "eps_weak", False).fillna(False).astype(bool).tolist()
    near = _col(data, "near", False).fillna(False).astype(bool).tolist()
    quality = _col(data, "quality", None).tolist()

    def _style(row):
        styles = [""] * len(row)
        color = step_color(steps[row.name])
        if color:
            styles[row.index.get_loc(ACTION)] = f"background-color: {color}; font-weight: 700"
            measure = PE_VS if is_stock[row.name] else FROM_HIGH
            styles[row.index.get_loc(measure)] = f"background-color: {color}"
        if near[row.name] and not color:
            styles[row.index.get_loc(BUY_BELOW)] = NEAR_STYLE
        if weak[row.name]:
            styles[row.index.get_loc(ACTION)] = WEAK_STYLE
        if quality[row.name] in (PASS, FAIL):
            styles[row.index.get_loc(CHECK)] = (GAIN_COLOR if quality[row.name] == PASS
                                                else LOSS_COLOR)
        if over[row.name]:
            styles[row.index.get_loc(ACTION)] = OVER_CAP_STYLE
            styles[row.index.get_loc(FUND_SHARE)] = OVER_CAP_STYLE
        gain = gains[row.name]
        if pd.notna(gain) and gain != 0:
            tone = GAIN_COLOR if gain > 0 else LOSS_COLOR
            styles[row.index.get_loc(GAIN)] = tone
            styles[row.index.get_loc(GAIN_PCT)] = tone
        return styles

    st.dataframe(show.style.apply(_style, axis=1).format({"Units / amount": "{:,.4f}"}, na_rep="—"),
                 hide_index=True, use_container_width=True,
                 column_config=_column_config())


PINNED = (ACTION, CHECK, GAIN, GAIN_PCT, "Ticker")
# Price columns right after the pinned ones: what to buy and at what price.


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
    """Pin the decision columns so they stay visible when scrolling right
    (older Streamlit without `pinned`: same order, not pinned)."""
    config = {}
    for name in PINNED:
        width = "medium" if name == ACTION else None
        try:
            config[name] = st.column_config.TextColumn(name, width=width, pinned=True)
        except TypeError:
            config[name] = st.column_config.TextColumn(name, width=width)
    return config


def _performance_line(data: pd.DataFrame) -> None:
    """Best / worst performer (gain %) and how many rows need a decision,
    for the holdings shown."""
    ranked = data[data["gain_pct"].notna() & (data["asset_type"] != "Cash")]
    parts = []
    if not ranked.empty:
        best = ranked.loc[pd.to_numeric(ranked["gain_pct"]).idxmax()]
        worst = ranked.loc[pd.to_numeric(ranked["gain_pct"]).idxmin()]
        parts.append(f"🏆 Best: **{best['ticker']}** {best['gain_pct']:+.2f}%")
        if worst["ticker"] != best["ticker"]:
            parts.append(f"🔻 Worst: **{worst['ticker']}** {worst['gain_pct']:+.2f}%")
    steps = int(data["dip_step"].notna().sum())
    capped = int(data["over_cap"].fillna(False).astype(bool).sum())
    near = int(_col(data, "near", False).fillna(False).astype(bool).sum())
    weak = int(_col(data, "wait_step").notna().sum())
    parts.append(f"🟢 Worth buying: **{steps}**")
    if near:
        parts.append(f"🟡 Close to a buy price: **{near}**")
    if weak:
        parts.append(f"⛔ Cheap but failing the quality gate: **{weak}**")
    if capped:
        parts.append(f"🔵 Over size cap: **{capped}**")
    st.markdown(" · ".join(parts))


def _filter_sort_controls(df: pd.DataFrame) -> pd.DataFrame:
    """Filters (fund, account, asset class, type, action) + sort, applied to the
    raw numbers before formatting so money and % sort as numbers."""
    with st.container(border=True):
        st.markdown("**Filter and sort**: applies to Top 3 to watch and the table "
                    "(empty filter = show all)")
        kind = st.radio("Show", list(KINDS), horizontal=True, key="holdings_kind",
                        help="All holdings, only ETFs, or only individual stocks.")
        cols = st.columns(len(FILTER_COLUMNS) + 1)
        filters = {}
        for col, label in zip(cols, FILTER_COLUMNS):
            filters[label] = col.multiselect(label, filter_values(df, label),
                                             key=f"holdings_filter_{label}")
        groups = sorted(set(df.apply(action_group, axis=1)),
                        key=lambda g: (g == NO_SIGNAL, g == "Hold", g == OVER_CAP, g == EPS_WEAK,
                                       g != BUY_MORE, g))
        actions = cols[-1].multiselect("Action", groups, key="holdings_filter_action")
        sort_col, under_col, rev_col = st.columns([3, 1, 1])
        sort_label = sort_col.selectbox("Sort by", list(HOLDING_SORTS),
                                        key="holdings_sort")
        under_col.markdown("<div style='height: 1.8rem'></div>", unsafe_allow_html=True)
        under = under_col.toggle("Only under target", key="holdings_filter_under",
                                 help="Only holdings whose asset class is below its "
                                      "target % in that fund.")
        rev_col.markdown("<div style='height: 1.8rem'></div>", unsafe_allow_html=True)
        reverse = rev_col.toggle("Reverse order", key="holdings_sort_reverse")
    out = filter_and_sort_holdings(df, filters, actions, sort_label, reverse, under, kind)
    if len(out) != len(df):
        st.markdown(f"Showing **{len(out)}** of {len(df)} holdings.")
    return out
