"""Buy signals: Today's report, rule card, steps / zones editors and the
watch list (Investment Strategy)."""
from html import escape

import pandas as pd  # type: ignore
import psycopg2  # type: ignore
import streamlit as st  # type: ignore

from backend.portfolio_backend import (EPS_SETTINGS, STOCK_CAP, WATCH_COLUMNS,
                                       clean_watchlist, fetch_dip_steps, fetch_eps_limits,
                                       fetch_portfolio_setting, fetch_watchlist,
                                       write_dip_steps, write_portfolio_setting,
                                       write_watchlist)
from modules.settings.list_editor import run_in_transaction
from utils.daily_report import GROUPS, HEADERS, report_rows
from utils.portfolio_allocation import zone_name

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

REPORT_CELL = ("padding:8px 10px;border-bottom:1px solid rgba(128,128,128,0.35);"
               "border-left:0;border-right:0;border-top:0;text-align:left;vertical-align:top")


def _report_title(rows: pd.DataFrame) -> str:
    """The answer in one line: "3 worth buying (VFV.TO, MSFT) · 1 close to a buy price"."""
    buys = rows[rows["group"] == "buy"]
    tickers = ", ".join(dict.fromkeys(buys["ticker"]))
    parts = [f"{len(buys)} worth buying ({tickers})" if len(buys) else "nothing worth buying"]
    for group, label in (("near", "close to a buy price"), ("skip", "cheap but don't add")):
        count = int((rows["group"] == group).sum())
        if count:
            parts.append(f"{count} {label}")
    return "📬 Today's report: " + " · ".join(parts)


def _report_table(rows: pd.DataFrame) -> str:
    """One group as a plain table in the app's own colours (dark or light)."""
    head = "".join(f"<th style='{REPORT_CELL};white-space:nowrap'>{h}</th>" for h in HEADERS)
    body = []
    for row in rows.itertuples():
        kind = "stock" if row.asset_type == "Stock" else "ETF"
        cells = [f"<b>{escape(row.ticker)}</b><br><span style='opacity:0.75'>{kind} · "
                 f"{escape(str(row.fund))}</span>",
                 escape(row.signal), escape(row.buy_pct), escape(row.price),
                 f"<b>{escape(row.buy_below)}</b>", escape(row.next_level), escape(row.why)]
        cells[1] = f"<span style='white-space:nowrap'>{cells[1]}</span>"
        body.append("<tr>" + "".join(f"<td style='{REPORT_CELL}'>{c}</td>" for c in cells)
                    + "</tr>")
    return ("<table style='width:100%;border-collapse:collapse'>"
            f"<tr>{head}</tr>{''.join(body)}</table>")


def daily_report_box(signals: pd.DataFrame, allocation: pd.DataFrame) -> None:
    """What to buy today: the only place on the Dashboard with buy signals
    (2026-12-26). Same rows as the daily e-mail; the closed title already
    says how many and which."""
    rows = report_rows(signals, allocation)
    with st.expander(_report_title(rows), expanded=False):
        if rows.empty:
            st.markdown("No ETF at a dip step and no stock in or near a P/E buy zone.")
        else:
            st.markdown("**Buy %** = share of your dip reserve. **Buy below** = the price to set "
                        "your order at. **Next level** = the deeper step. Asset classes under "
                        "target come first.")
        for group, title in GROUPS:
            part = rows[rows["group"] == group]
            if not part.empty:
                st.markdown(f"**{title}**")
                st.markdown(_report_table(part), unsafe_allow_html=True)
        st.caption("Same lists as the daily e-mail, which is sent only on days with something "
                   "worth buying (setup: RUNBOOK.md).")


def action_legend(steps: list, stock_steps: list, stock_cap) -> None:
    """Collapsed legend of the P/E and buy prices columns: what each Action means."""
    with st.expander("ℹ️ What the actions mean", expanded=False):
        left, right = st.columns(2)
        with left:
            st.markdown("**ETFs** (vs 52-week high)")
            st.markdown("\n".join(
                f"- **Step {n}**: {d:g}%+ below the 52-week high → buy {b:g}% of dip reserve"
                for n, (d, b) in enumerate(sorted(steps), start=1)) or "No steps set.")
        with right:
            st.markdown("**Individual stocks** (P/E vs normal P/E, after the quality gate)")
            st.markdown("\n".join(
                f"- **{zone_name(n, len(stock_steps))}**: P/E {d:g}%+ below normal → "
                f"buy {b:g}% of dip reserve"
                for n, (d, b) in enumerate(sorted(stock_steps), start=1)) or "No zones set.")
            if stock_cap:
                st.markdown(f"- **Over cap**: stock above {stock_cap:g}% of its fund → "
                            "don't add")
        st.markdown("- **Wait** = P/E a little above normal · **Avoid adding** = well above.\n"
                    "- **Don't add** = fails the quality gate · **Check by hand** = "
                    "P/E not reliable for this stock.\n"
                    "- **Hold** = no ETF step reached.\n- **—** = no signal (no "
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
