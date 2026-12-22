"""Individual stocks (MONEY_RULES.md s.5, 2026-12-21): quality gate, then
P/E vs normal P/E value zones, size cap first; ETFs keep the 52-week-high
steps. Also buy-below prices, the watch list, the All / ETFs / Individual
stocks switch and the figures read from Yahoo."""
import pandas as pd
import pytest

from backend.live_price_fetch import eps_from_info, normal_pe_from
from backend.portfolio_backend import clean_watchlist
from utils import portfolio_allocation as pa

LIMITS = {"eps_min_growth_pct": 0.0, "pe_wait_above_pct": 10.0, "near_buy_pct": 5.0}
ETF_STEPS = [(8.0, 20.0), (10.0, 25.0), (15.0, 25.0), (20.0, 30.0)]
ZONES = [(0.0, 20.0), (10.0, 25.0), (20.0, 30.0)]


def _stock(**figures):
    return {"eps_trailing": 5.0, "eps_forward": 6.0, "eps_growth_pct": 12.0, **figures}


@pytest.mark.parametrize("figures, status", [
    ({}, pa.PASS),
    ({"eps_trailing": None}, pa.UNKNOWN),
    ({"eps_trailing": -1.0}, pa.FAIL),                           # no profit
    ({"eps_forward": 4.0, "eps_growth_pct": -3.0}, pa.FAIL),     # outlook getting worse
    ({"eps_forward": 4.0, "eps_growth_pct": 2.0}, pa.PASS),      # still growing
    ({"eps_forward": None, "eps_growth_pct": None}, pa.UNKNOWN),
    ({"pe_unreliable": True}, pa.MANUAL),                        # cyclical: check by hand
])
def test_quality_gate(figures, status):
    assert pa.stock_quality(_stock(**figures), LIMITS)[0] == status


@pytest.mark.parametrize("price, zone, step, buy", [
    (75.0, "Strong buy", 3, 30.0),     # P/E 12.5 vs 20: 37.5% below
    (102.0, "Buy", 2, 25.0),           # P/E 17: 15% below
    (114.0, "Moderate buy", 1, 20.0),  # P/E 19: 5% below
    (120.0, "Moderate buy", 1, 20.0),  # P/E 20: exactly normal
    (126.0, "Wait", None, None),       # 5% above
    (138.0, "Avoid adding", None, None),  # 15% above
])
def test_value_zones(price, zone, step, buy):
    df = pd.DataFrame([dict(ticker="T", asset_type="Stock", current_price=price,
                            normal_pe=20.0, **_stock())])
    out = pa.add_dip_signals(df, ETF_STEPS, ZONES, 5.0, LIMITS).iloc[0]
    assert out["zone"] == zone
    assert (out["dip_step"] == step) if step else pd.isna(out["dip_step"])
    assert out["pe_basis"] == "forward" and out["pe_now"] == pytest.approx(price / 6.0)
    if buy:
        assert out["dip_action"].startswith(f"{zone} · buy {buy:g}%") and out["buy_more"]


def test_buy_below_prices():
    # Normal P/E 20 × forward EPS 6 = 120 at normal; zones 0 / 10 / 20% below.
    df = pd.DataFrame([dict(ticker="T", asset_type="Stock", current_price=110.0,
                            normal_pe=20.0, **_stock()),
                       dict(ticker="E", asset_type="ETF", current_price=95.0, high_52w=100.0)])
    out = pa.add_dip_signals(df, ETF_STEPS, ZONES, None, LIMITS).set_index("ticker")
    assert out.loc["T", "buy_below"] == pytest.approx(120.0)
    assert out.loc["T", "next_below"] == pytest.approx(108.0)
    assert out.loc["T", "next_buy_pct"] == 25.0
    # ETF not at a step yet: first step 8% below the high, and it is close (within 5%).
    assert out.loc["E", "buy_below"] == pytest.approx(92.0) and out.loc["E", "buy_pct"] == 20.0
    assert bool(out.loc["E", "near"]) and pd.isna(out.loc["E", "dip_step"])


def test_own_normal_pe_beats_the_fetched_median():
    row = dict(normal_pe=15.0, normal_pe_5y=25.0)
    assert pa.normal_pe(row) == 15.0
    assert pa.normal_pe(dict(normal_pe=None, normal_pe_5y=25.0)) == 25.0


def test_quality_fail_is_dont_add_even_in_a_zone():
    df = pd.DataFrame([dict(ticker="W", asset_type="Stock", current_price=60.0, normal_pe=20.0,
                            eps_trailing=5.0, eps_forward=4.0, eps_growth_pct=-10.0)])
    out = pa.add_dip_signals(df, ETF_STEPS, ZONES, 5.0, LIMITS).iloc[0]
    assert out["dip_action"] == "Don't add · earnings outlook getting worse"
    assert pd.isna(out["dip_step"]) and out["wait_step"] == 3
    assert pa.action_group(out) == pa.EPS_WEAK and not pa.is_signal(out)


def test_pe_not_reliable_is_check_by_hand():
    df = pd.DataFrame([dict(ticker="C", asset_type="Stock", current_price=60.0, normal_pe=20.0,
                            pe_unreliable=True, **_stock())])
    out = pa.add_dip_signals(df, ETF_STEPS, ZONES, 5.0, LIMITS).iloc[0]
    assert out["dip_action"].startswith("Check by hand") and pd.isna(out["dip_step"])


def test_no_normal_pe_is_no_signal():
    df = pd.DataFrame([dict(ticker="N", asset_type="Stock", current_price=60.0, **_stock())])
    out = pa.add_dip_signals(df, ETF_STEPS, ZONES, 5.0, LIMITS).iloc[0]
    assert out["dip_action"].startswith("No signal · no normal P/E") and pd.isna(out["dip_step"])


def test_watchlist_adds_tickers_and_settings_to_holdings():
    holdings = pd.DataFrame([dict(ticker="AAA", asset_type="Stock", account_name="TFSA",
                                  market_value_cad=100.0)])
    watch = pd.DataFrame([
        dict(ticker="AAA", asset_type="Stock", fund_category=None, asset_class=None,
             normal_pe=18.0, pe_unreliable=True, notes="held", is_active=True),
        dict(ticker="BBB", asset_type="ETF", fund_category="Ret", asset_class="Global",
             normal_pe=None, pe_unreliable=False, notes=None, is_active=True),
        dict(ticker="OFF", asset_type="ETF", fund_category=None, asset_class=None,
             normal_pe=None, pe_unreliable=False, notes=None, is_active=False),
    ])
    out = pa.with_watchlist(holdings, watch).set_index("ticker")
    assert set(out.index) == {"AAA", "BBB"}            # inactive left out, no duplicate
    assert out.loc["AAA", "normal_pe"] == 18.0 and bool(out.loc["AAA", "pe_unreliable"])
    assert not out.loc["AAA", "is_watch"] and bool(out.loc["BBB", "is_watch"])
    assert out.loc["BBB", "account_name"] == pa.WATCH_ACCOUNT
    assert pd.isna(out.loc["BBB", "market_value_cad"])   # never counted in the totals


def test_clean_watchlist_checks_rows():
    rows, problems = clean_watchlist([
        {"ticker": " msft ", "asset_type": "Stock", "normal_pe": 30},
        {"ticker": "MSFT", "asset_type": "Stock"},
        {"ticker": "x", "asset_type": "Bond"},
        {"ticker": "y", "asset_type": "ETF", "normal_pe": -2},
        {"ticker": "", "asset_type": "ETF"},
    ])
    assert [r["ticker"] for r in rows] == ["MSFT"] and rows[0]["normal_pe"] == 30.0
    assert len(problems) == 3


@pytest.mark.parametrize("kind, expected", [
    ("All", {"S", "E", "CASH"}), ("ETFs", {"E"}), ("Individual stocks", {"S"}),
])
def test_all_etf_stock_switch(kind, expected):
    df = pd.DataFrame({"ticker": ["S", "E", "CASH"], "asset_type": ["Stock", "ETF", "Cash"]})
    assert set(pa.filter_and_sort_holdings(df, kind=kind)["ticker"]) == expected


def test_eps_figures_from_yahoo_info():
    figures = eps_from_info({"trailingEps": 5.0, "forwardEps": 6.0, "trailingPE": 20.123,
                             "trailingPegRatio": 1.234, "earningsGrowth": 0.125})
    assert figures == {"eps_trailing": 5.0, "eps_forward": 6.0, "pe_ratio": 20.12,
                       "peg_ratio": 1.23, "eps_growth_pct": 12.5}
    figures = eps_from_info({"trailingEps": 4.0, "trailingPE": "Infinity"}, price=100.0)
    assert figures["pe_ratio"] == 25.0 and figures["eps_growth_pct"] is None


def test_normal_pe_is_the_5_year_median_of_quarterly_pe():
    days = pd.date_range("2021-01-01", "2025-12-31", freq="D", tz="America/New_York")
    closes = pd.Series(100.0, index=days)
    quarters = pd.date_range("2020-03-31", "2025-09-30", freq="QE", tz="America/New_York")
    eps = pd.Series(1.25, index=quarters)          # TTM EPS 5 -> P/E 20 every quarter
    eps.iloc[-4:] = 2.5                            # last year: TTM rises to 10 -> lower P/E
    assert normal_pe_from(closes, eps) == 20.0
    assert normal_pe_from(closes, eps.iloc[:5]) is None   # too few quarters
