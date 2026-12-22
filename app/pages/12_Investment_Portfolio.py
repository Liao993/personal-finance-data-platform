import streamlit as st  # type: ignore

from backend.portfolio_backend import (
    fetch_investment_funds,
    fetch_last_price_update,
    fetch_usd_cad_rate,
)
from backend.live_price_fetch import run_manual_price_fetch
from backend.portfolio_signals import holdings_with_cash, load_signals, portfolio_orders
from utils.reference_data import get_asset_classes

from modules.portfolio.components.allocation_views import (
    by_account_view, by_fund_view, portfolio_kpis,
)
from modules.portfolio.components.holdings_table import display_holdings_table
from modules.portfolio.components.dip_signals import (action_legend, dip_steps_editor,
                                                      daily_report_box, dip_summary_line,
                                                      eps_rule_editor, watchlist_editor)
from modules.portfolio.components.holdings_editor import holdings_editor
from modules.portfolio.components.targets_editor import targets_editor

st.set_page_config(page_title="Investment Portfolio", page_icon="📊", layout="wide")

# Bigger text for exactly the main mode buttons (Fetch Live Prices /
# Dashboard / Investment Strategy / Manage Holdings). Each is preceded by a tiny invisible
# marker span; the CSS reaches only the button right after its own marker.
st.markdown(
    """
    <style>
    div[data-testid="stMarkdown"]:has(#big-btn-fetch) + div[data-testid="stButton"] button,
    div[data-testid="stMarkdown"]:has(#big-btn-dashboard) + div[data-testid="stButton"] button,
    div[data-testid="stMarkdown"]:has(#big-btn-targets) + div[data-testid="stButton"] button,
    div[data-testid="stMarkdown"]:has(#big-btn-manage) + div[data-testid="stButton"] button {
        font-size: 28px !important;
        font-weight: 700 !important;
        padding: 0.6em 1.2em !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


def init_session_state():
    defaults = {
        "portfolio_mode": "dashboard",
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def render_freshness_banner_and_trigger():
    last_update = fetch_last_price_update()
    fx_rate = fetch_usd_cad_rate()
    col1, col2 = st.columns([3, 1])

    with col1:
        if last_update is None:
            st.info(
                "No live price data yet. Holdings below show units only until "
                "you click 'Fetch Live Prices' for the first time."
            )
        else:
            fx_line = (
                f" | 1 USD = {fx_rate:.4f} CAD" if fx_rate else " | USD→CAD rate not fetched yet"
            )
            st.markdown(
                f"<p style='color: gray; font-size: 16px; padding-top: 10px;'>"
                f"Last price update: {last_update}{fx_line}</p>",
                unsafe_allow_html=True,
            )

    with col2:
        st.markdown('<span id="big-btn-fetch"></span>', unsafe_allow_html=True)
        if st.button("🔄 Fetch Live Prices", use_container_width=True):
            with st.spinner("Fetching current prices and USD→CAD rate from Yahoo Finance..."):
                result = run_manual_price_fetch()

            if result["total"] == 0:
                st.warning("No holdings yet — add a holding first, then fetch prices.")
            elif result["success"] == result["total"]:
                msg = f"✅ Updated prices for all {result['success']} ticker(s)."
                if result["fx_fetched"]:
                    msg += f" USD→CAD rate: {result['fx_rate']:.4f}."
                else:
                    msg += " ⚠️ Could not fetch the USD→CAD rate this time."
                if result.get("eps_failed"):
                    msg += f" No EPS data for: {', '.join(result['eps_failed'])}."
                if result.get("normal_pe_missing"):
                    msg += (" No 5-year P/E history for: "
                            f"{', '.join(result['normal_pe_missing'])} (type your own normal "
                            "P/E on the watch list in 🎯 Investment Strategy).")
                st.success(msg)
            elif result["success"] > 0:
                msg = (
                    f"⚠️ Updated {result['success']} of {result['total']} ticker(s). "
                    f"Failed: {', '.join(result['failed'])} "
                    "(check the ticker symbol is correct and try again)."
                )
                if not result["fx_fetched"]:
                    msg += " Also failed to fetch the USD→CAD rate."
                st.warning(msg)
            else:
                st.error(
                    f"❌ Could not fetch any prices. Failed: {', '.join(result['failed'])}. "
                    "Check your tickers are valid exchange symbols."
                )
            st.rerun()


def render_dashboard_mode():
    data = load_signals()
    df, classes, funds = data["holdings"], data["classes"], data["funds"]
    signals, allocation = data["signals"], data["allocation"]

    # Top = KPI cards only (2026-12-15); signals live in All holdings.
    portfolio_kpis(df, funds)
    dip_summary_line(signals, allocation)
    daily_report_box(signals, allocation)
    st.divider()
    by_fund_view(df, data["targets"], classes, funds)
    st.divider()
    by_account_view(df, classes, funds)
    st.divider()
    st.subheader("All holdings")
    st.markdown("Your holdings **plus your watch list**. **Action**: ETFs = dip step vs the "
                "52-week high; stocks = quality gate, then **P/E vs normal P/E** zone "
                "(Moderate buy / Buy / Strong buy / Wait / Avoid adding). **Buy below** = the "
                "price to set your order at; **Next level** = the deeper zone. Gains green, "
                "losses red. Filters and Sort by change Top 3 to watch and the table.")
    action_legend(data["steps"], data["stock_steps"], data["stock_cap"])
    display_holdings_table(signals, allocation)


def render_targets_mode():
    _, funds = portfolio_orders()
    targets_editor(holdings_with_cash(), get_asset_classes(), funds,
                   fetch_investment_funds())
    st.divider()
    dip_steps_editor()
    eps_rule_editor()
    st.divider()
    watchlist_editor(funds, get_asset_classes())


def render_manage_holdings_mode():
    holdings_editor()


def portfolio_holdings_page():
    init_session_state()

    st.markdown(
        "<h1 style='text-align: center; color: #00ab41;'>Investment Portfolio</h1>",
        unsafe_allow_html=True,
    )

    render_freshness_banner_and_trigger()
    st.write(" ")

    col1, col_targets, col2 = st.columns(3)
    with col1:
        st.markdown('<span id="big-btn-dashboard"></span>', unsafe_allow_html=True)
        if st.button("📊 Dashboard", use_container_width=True):
            st.session_state["portfolio_mode"] = "dashboard"
            st.rerun()
    with col_targets:
        st.markdown('<span id="big-btn-targets"></span>', unsafe_allow_html=True)
        if st.button("🎯 Investment Strategy", use_container_width=True):
            st.session_state["portfolio_mode"] = "targets"
            st.rerun()
    with col2:
        st.markdown('<span id="big-btn-manage"></span>', unsafe_allow_html=True)
        if st.button("⚙️ Manage Holdings", use_container_width=True):
            st.session_state["portfolio_mode"] = "manage"
            st.rerun()

    st.divider()

    if st.session_state["portfolio_mode"] == "dashboard":
        render_dashboard_mode()
    elif st.session_state["portfolio_mode"] == "targets":
        render_targets_mode()
    else:
        render_manage_holdings_mode()


if __name__ == "__main__":
    portfolio_holdings_page()
