"""Buy signals: dashboard lines, rule card, steps / zones editors and the
watch list (Investment Strategy)."""
import pandas as pd  # type: ignore
import psycopg2  # type: ignore
import streamlit as st  # type: ignore

from backend.portfolio_backend import (EPS_SETTINGS, STOCK_CAP, WATCH_COLUMNS,
                                       clean_watchlist, fetch_dip_steps, fetch_eps_limits,
                                       fetch_portfolio_setting, fetch_watchlist,
                                       write_dip_steps, write_portfolio_setting,
                                       write_watchlist)
from modules.portfolio.components.holdings_table import step_color
from modules.settings.list_editor import run_in_transaction
from utils.portfolio_allocation import strategy_signals, top_to_watch, zone_name

HOW_IT_WORKS = (
    "**One rule card** (MONEY_RULES.md s.5). Figures come from Yahoo Finance with "
    "🔄 Fetch Live Prices and the daily job.\n\n"
    "**ETFs**: latest price vs the **52-week high**. The deepest step reached gives the "
    "buy % (left table).\n\n"
    "**Individual stocks**, in this order:\n"
    "1. **Quality gate** (don't buy just because P/E fell): EPS > 0 and the earnings "
    "outlook not getting worse (forward EPS ≥ trailing EPS, or EPS growth ≥ the % below). "
    "Fails → **Don't add**. Ticked *P/E not reliable* on the watch list (cyclical or "
    "volatile earnings) → **Check by hand** (EV/EBITDA, free cash flow).\n"
    "2. **Value zone**: today's P/E (forward if Yahoo has it, else trailing) vs the stock's "
    "**normal P/E** (5-year median, or your own on the watch list). At least the % in "
    "the right table below normal → that zone's buy % (Moderate buy / Buy / Strong buy). "
    "Up to the Wait % above normal → **Wait**; more → **Avoid adding**.\n"
    "3. **Size cap**: a stock above the cap (% of its fund's market value) → **don't add**, "
    "whatever the zone.\n\n"
    "**Buy %** = share of your own dip reserve; buy in stages, one zone at a time. "
    "**Buy below** = the price to set your order at (ETF: 52-week high × (1 − drop); "
    "stock: normal P/E × (1 − %) × EPS)."
)

def _line(color: str, html: str) -> str:
    return (f"<div style='background:{color};padding:6px 10px;border-radius:6px;"
            f"margin:4px 0'>{html}</div>")


def _plan_text(row) -> str:
    """That asset class vs the fund's strategy."""
    gap = row.gap_pts
    if pd.isna(gap) or pd.isna(row.target_pct) or row.target_pct == 0:
        return f"{row.asset_class} has no target % in this fund (🎯 Investment Strategy)"
    if gap < 0:
        return (f"✅ {row.asset_class} is <b>{abs(gap):.1f} pts under</b> target "
                f"(buy ~${row.to_trade:,.0f} to reach {row.target_pct:g}%)")
    if gap > 0:
        return f"⚠️ {row.asset_class} is already {gap:.1f} pts over target ({row.target_pct:g}%)"
    return f"{row.asset_class} is on target ({row.target_pct:g}%)"


def _count_text(rows: pd.DataFrame) -> str:
    buys = int(rows["dip_step"].notna().sum())
    stocks = int(rows["buy_more"].fillna(False).astype(bool).sum())
    blocked = int(rows["capped_step"].notna().sum())
    weak = int(rows["wait_step"].notna().sum())
    text = f"{buys} worth buying ({buys - stocks} ETF, {stocks} stock)"
    if weak:
        text += f" · {weak} cheap but failing the quality gate"
    return text + (f" · {blocked} blocked by the size cap" if blocked else "")


def dip_summary_line(signals: pd.DataFrame, allocation: pd.DataFrame) -> None:
    """One line under the KPI cards; details in All holdings > Top 3 to watch."""
    if signals.empty:
        return
    every = strategy_signals(signals, allocation)
    if every.empty:
        return
    under = strategy_signals(signals, allocation, under_target_only=True)
    st.markdown(f"📉 **Buy signals** (holdings + watch list): {_count_text(every)} "
                f"({len(under)} in classes under target). See **Top 3 to watch** in All holdings.")


def daily_report_box(signals: pd.DataFrame, allocation: pd.DataFrame) -> None:
    """The daily e-mail's text, built from the signals on screen (closed
    expander under the KPI cards)."""
    from datetime import date

    from utils.daily_report import build_report, report_rows
    report = build_report(report_rows(signals, allocation), date.today())
    title = ("📬 Today's report (same as the daily e-mail)" if report
             else "📬 Today's report: no buy signal (no e-mail today)")
    with st.expander(title, expanded=False):
        if report is None:
            st.markdown("No ETF at a dip step and no stock in a P/E buy zone. "
                        "The daily e-mail is only sent on days with a buy signal.")
            return
        st.markdown(f"**{report['subject']}**")
        st.markdown(report["html"], unsafe_allow_html=True)
        st.caption("Sent Mon-Fri after `./prod.sh schedule-prices daily` and "
                   "`./prod.sh report-email setup` (see RUNBOOK.md). Only market prices: no "
                   "holding values, units, prices you paid or account names.")


def top_watch_box(filtered: pd.DataFrame, allocation: pd.DataFrame) -> None:
    """Top 3 buy signals among the holdings the filters left (pick a Fund to
    focus): under-target classes first, then deepest step."""
    top = top_to_watch(filtered, allocation, 3)
    funds = list(dict.fromkeys(filtered["fund_category"].fillna("(No fund)")))
    scope = funds[0] if len(funds) == 1 else "all funds shown"
    with st.container(border=True):
        st.markdown(f"**👀 Top 3 to watch** ({scope})")
        if top.empty:
            st.markdown("No buy step reached here. Hold.")
            return
        lines = []
        for row in top.itertuples():
            below = (f" · set your order below <b>${row.buy_below:,.2f}</b>"
                     if pd.notna(row.buy_below) else "")
            lines.append(_line(
                step_color(row.dip_step),
                f"<b>{row.ticker}</b> · {row.fund} · {row.asset_class} · "
                f"{_position(row)}→ <b>{row.dip_action}</b>{below}"
                f"<br><span style='font-size:0.92em'>{_plan_text(row)}</span>"))
        st.markdown("".join(lines), unsafe_allow_html=True)
        st.markdown("Under-target classes first, then the deepest step. Over-cap stocks and "
                    "stocks failing the quality gate are left out. Buy % = share of your "
                    "dip reserve.")


def _position(row) -> str:
    """"9.10% below its 52-week high ($33.00) " or "P/E 16.2 vs normal 21.0 "."""
    if row.asset_type == "Stock":
        if pd.isna(row.pe_now) or pd.isna(row.normal_pe_used):
            return ""
        return f"P/E {row.pe_now:.1f} vs normal {row.normal_pe_used:.1f} "
    if pd.isna(row.depth_pct):
        return ""
    ref = f" (${row.reference_price:,.2f})" if pd.notna(row.reference_price) else ""
    return f"{abs(row.depth_pct):.2f}% below its 52-week high{ref} "


def action_legend(steps: list, stock_steps: list, stock_cap) -> None:
    """Collapsed legend under All holdings: what each Action step means."""
    with st.expander("ℹ️ What the Action steps mean", expanded=False):
        def ladder(rows, measure):
            return "".join(
                _line(step_color(n), f"<b>Step {n}</b>: {d:g}%+ below {measure} → "
                      f"buy {b:g}% of dip reserve")
                for n, (d, b) in enumerate(sorted(rows), start=1))
        left, right = st.columns(2)
        with left:
            st.markdown("**ETFs** (vs 52-week high)")
            st.markdown(ladder(steps, "the 52-week high") or "No steps set.",
                        unsafe_allow_html=True)
        with right:
            st.markdown("**Individual stocks** (P/E vs normal P/E, after the quality gate)")
            st.markdown("".join(
                _line(step_color(n), f"<b>{zone_name(n, len(stock_steps))}</b>: P/E {d:g}%+ "
                      f"below normal → buy {b:g}% of dip reserve")
                for n, (d, b) in enumerate(sorted(stock_steps), start=1)) or "No zones set.",
                unsafe_allow_html=True)
            if stock_cap:
                st.markdown(_line("rgba(52, 152, 219, 0.35)",
                                  f"<b>Over cap</b>: stock above {stock_cap:g}% of its "
                                  "fund → don't add"), unsafe_allow_html=True)
        st.markdown("- **Wait** = P/E a little above normal · **Avoid adding** = well above.\n"
                    "- **Don't add** (grey) = fails the quality gate · **Check by hand** = "
                    "P/E not reliable for this stock.\n"
                    "- **Hold** = no ETF step reached.\n- **—** = no signal (cash, or no "
                    "price / EPS / normal P/E yet).\n- Change the steps and zones in "
                    "🎯 Investment Strategy.")


def _ladder_editor(asset_type: str, measure: str, min_drop: float = 0.01) -> None:
    steps = fetch_dip_steps(asset_type)
    drop_col = f"{measure} %"
    frame = pd.DataFrame(steps, columns=[drop_col, "Buy % of dip reserve"])
    edited = st.data_editor(
        frame,
        column_config={
            drop_col: st.column_config.NumberColumn(
                min_value=min_drop, max_value=99.99, step=0.5, format="%.2f", required=True),
            "Buy % of dip reserve": st.column_config.NumberColumn(
                min_value=0.01, max_value=100.0, step=1.0, format="%.2f", required=True),
        },
        num_rows="dynamic", hide_index=True, use_container_width=True,
        key=f"portfolio_dip_steps_{asset_type}",
    )
    rows = [(round(float(d), 2), round(float(b), 2))
            for d, b in edited.dropna().itertuples(index=False)]
    total = sum(b for _, b in rows)
    note = f"Buy % adds up to {total:.2f}%"
    if abs(total - 100) <= 0.005:
        st.markdown(note + " ✅ (the whole reserve by the last step).")
    else:
        st.markdown(note + " (100% = the whole reserve is used by the last step).")
    if st.button(f"💾 Save {asset_type} steps", key=f"portfolio_save_dip_steps_{asset_type}"):
        drops = [d for d, _ in rows]
        if len(set(drops)) != len(drops):
            st.error("Nothing saved: two steps have the same drop %.")
            return
        try:
            run_in_transaction(lambda cursor: write_dip_steps(cursor, rows, asset_type))
        except (RuntimeError, psycopg2.Error) as error:
            st.error(f"Nothing saved: {error}")
            return
        st.success(f"{asset_type} dip-buy steps saved.")
        st.rerun()


def dip_steps_editor() -> None:
    st.subheader("📉 Buy rules")
    with st.expander("📋 The rule card (how signals are worked out)", expanded=False):
        st.markdown(HOW_IT_WORKS)
    etf_col, stock_col = st.columns(2)
    with etf_col, st.container(border=True):
        st.markdown("**ETFs**: drop below the 52-week high")
        _ladder_editor("ETF", "Drop below 52-wk high")
    with stock_col, st.container(border=True):
        st.markdown("**Individual stocks**: value zones (P/E below normal). "
                    "0% = Moderate buy as soon as P/E is at or below normal.")
        _ladder_editor("Stock", "P/E at least this % below normal", min_drop=0.0)
        cap = fetch_portfolio_setting(STOCK_CAP, 5.0)
        new_cap = st.number_input(
            "Size cap: max % of its fund for one stock (0 = no cap)",
            min_value=0.0, max_value=100.0, value=float(cap or 0), step=0.5,
            format="%.2f", key="portfolio_stock_cap")
        if st.button("💾 Save size cap", key="portfolio_save_stock_cap"):
            try:
                run_in_transaction(lambda cursor: write_portfolio_setting(
                    cursor, STOCK_CAP, round(new_cap, 2)))
            except (RuntimeError, psycopg2.Error) as error:
                st.error(f"Nothing saved: {error}")
                return
            st.success("Size cap saved.")
            st.rerun()


EPS_INPUTS = {
    "eps_min_growth_pct": ("Quality gate: EPS growth at least (%/yr), if forward EPS "
                           "is lower than trailing", 1.0),
    "pe_wait_above_pct": ("P/E up to this % above normal = Wait (more = Avoid adding)", 1.0),
    "near_buy_pct": ("'Close to a buy price' when within this % above it", 0.5),
}


def eps_rule_editor() -> None:
    """Stock rule settings (quality gate, Wait / Avoid, "close"), saved in
    portfolio_settings."""
    st.subheader("✅ Stock rule settings")
    limits = fetch_eps_limits()
    cols = st.columns(len(EPS_INPUTS))
    new = {}
    for col, (name, (label, step)) in zip(cols, EPS_INPUTS.items()):
        value = limits.get(name)
        new[name] = col.number_input(label, min_value=-100.0, max_value=999.0,
                                     value=float(EPS_SETTINGS[name] if value is None else value),
                                     step=step, format="%.2f", key=f"portfolio_{name}")
    if st.button("💾 Save stock rule settings", key="portfolio_save_eps_rule"):
        def write(cursor):
            for name, value in new.items():
                write_portfolio_setting(cursor, name, round(value, 2))
        try:
            run_in_transaction(write)
        except (RuntimeError, psycopg2.Error) as error:
            st.error(f"Nothing saved: {error}")
            return
        st.success("Stock rule settings saved.")
        st.rerun()


def watchlist_editor(funds: list, classes: list) -> None:
    """The watch list: tickers besides the holdings + per-ticker P/E settings."""
    st.subheader("👀 Watch list")
    st.markdown(
        "Your **holdings are always included**: add a holding here only to give it your "
        "own **normal P/E** or tick **P/E not reliable**. Add any other ticker (Yahoo "
        "symbol, e.g. `XEQT.TO`, `AAPL`) to get its signals in the table and the daily "
        "e-mail. Fund and asset class are optional (used for \"under target\"). Empty "
        "normal P/E = the 5-year median fetched from Yahoo. Then click 🔄 Fetch Live Prices.")
    watch = fetch_watchlist()
    frame = watch[WATCH_COLUMNS].copy() if not watch.empty else pd.DataFrame(columns=WATCH_COLUMNS)
    fetched = (watch.set_index("ticker")["normal_pe_5y"] if not watch.empty
               else pd.Series(dtype=float))
    frame["normal_pe_5y"] = frame["ticker"].map(fetched)
    edited = st.data_editor(
        frame,
        column_config={
            "ticker": st.column_config.TextColumn("Ticker", required=True),
            "asset_type": st.column_config.SelectboxColumn("Type", options=["ETF", "Stock"],
                                                           required=True, default="Stock"),
            "fund_category": st.column_config.SelectboxColumn("Fund (optional)", options=funds),
            "asset_class": st.column_config.SelectboxColumn("Asset class (optional)",
                                                            options=classes),
            "normal_pe": st.column_config.NumberColumn("Your normal P/E (optional)",
                                                       min_value=0.01, format="%.2f"),
            "normal_pe_5y": st.column_config.NumberColumn("5-yr median P/E (fetched)",
                                                          format="%.2f", disabled=True),
            "pe_unreliable": st.column_config.CheckboxColumn("P/E not reliable",
                                                             default=False),
            "notes": st.column_config.TextColumn("Notes"),
            "is_active": st.column_config.CheckboxColumn("Active", default=True),
        },
        num_rows="dynamic", hide_index=True, use_container_width=True,
        key="portfolio_watchlist",
    )
    if st.button("💾 Save watch list", key="portfolio_save_watchlist"):
        rows, problems = clean_watchlist(edited.drop(columns="normal_pe_5y").to_dict("records"))
        if problems:
            st.error("Nothing saved:\n\n" + "\n".join(f"- {p}" for p in problems))
            return
        try:
            run_in_transaction(lambda cursor: write_watchlist(cursor, rows))
        except (RuntimeError, psycopg2.Error) as error:
            st.error(f"Nothing saved: {error}")
            return
        st.success(f"Watch list saved ({len(rows)} tickers). Click 🔄 Fetch Live Prices "
                   "for new tickers.")
        st.rerun()
