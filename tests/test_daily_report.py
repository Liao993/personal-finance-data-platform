"""Daily "what to buy" report and e-mail (2026-12-21): only on days with
something worth buying, three lists (worth buying / close / cheap but don't
add) with buy %, price and buy-below price, and nothing private in it."""
import io
from datetime import date

import pandas as pd
import pytest

from jobs.daily_report import make_message, read_credentials
from utils import portfolio_allocation as pa
from utils.daily_report import build_report, report_rows

ETF_STEPS = [(8.0, 20.0), (10.0, 25.0), (15.0, 25.0), (20.0, 30.0)]
ZONES = [(0.0, 20.0), (10.0, 25.0), (20.0, 30.0)]
LIMITS = {"eps_min_growth_pct": 0.0, "pe_wait_above_pct": 10.0, "near_buy_pct": 5.0}
TARGETS = pd.DataFrame({"fund_category": ["Retirement", "Retirement"],
                        "asset_class": ["Global ETF", "Growth Stock"],
                        "target_pct": [80.0, 20.0]})


def _holdings(**changes):
    df = pd.DataFrame({
        "ticker": ["XEQT.TO", "GOOD", "WEAK", "NEAR.TO"],
        "asset_type": ["ETF", "Stock", "Stock", "ETF"],
        "account_name": ["My Secret Broker TFSA"] * 4,
        "fund_category": ["Retirement"] * 4,
        "asset_class": ["Global ETF", "Growth Stock", "Growth Stock", "Global ETF"],
        "currency": ["CAD", "USD", "USD", "CAD"],
        "units": [123.4567, 10.0, 10.0, 5.0],
        "current_price": [30.0, 90.0, 60.0, 95.0],
        "avg_book_price": [26.53, 101.17, 101.17, 91.11],
        "high_52w": [33.0, None, None, 100.0],
        "market_value_cad": [3703.70, 150.0, 150.0, 475.0],
        "eps_trailing": [None, 5.0, 5.0, None],
        "eps_forward": [None, 6.0, 4.0, None],
        "eps_growth_pct": [None, 12.0, -10.0, None],
        "normal_pe": [None, 20.0, 20.0, None],
    })
    for col, values in changes.items():
        df[col] = values
    return df


def _report(df):
    signals = pa.add_dip_signals(df, ETF_STEPS, ZONES, 5.0, LIMITS)
    allocation = pa.fund_allocation(df, TARGETS)
    rows = report_rows(pa.add_class_gap(signals, allocation), allocation)
    return rows, build_report(rows, date(2026, 12, 21))


def test_three_lists_with_buy_below_prices():
    rows, report = _report(_holdings())
    groups = rows.groupby("group")["ticker"].apply(list).to_dict()
    # Growth Stock is under its target, Global ETF over: GOOD first.
    assert groups == {"buy": ["GOOD", "XEQT.TO"], "near": ["NEAR.TO"], "skip": ["WEAK"]}
    good = rows.set_index("ticker").loc["GOOD"]
    # Forward P/E 15 vs normal 20 = 25% below -> Strong buy, 30%; levels from 20 × 6.
    assert good["signal"] == "Strong buy" and good["buy_pct"] == "30%"
    assert good["price"] == "US$90.00" and good["buy_below"] == "US$96.00"
    xeqt = rows.set_index("ticker").loc["XEQT.TO"]
    assert xeqt["signal"] == "Dip step 1" and xeqt["buy_below"] == "$30.36"
    assert xeqt["next_level"] == "25% below $29.70"
    assert report["buys"] == 2 and "GOOD, XEQT.TO" in report["subject"]
    for title in ("WORTH BUYING TODAY", "CLOSE TO A BUY PRICE", "CHEAP BUT DON'T ADD"):
        assert title in report["text"]
    assert "don't add: earnings outlook getting worse" in report["text"]
    assert "Growth Stock 13.3 pts under target" in report["text"]
    assert "<table" in report["html"] and "Buy below" in report["html"]


def test_no_email_without_something_worth_buying():
    df = _holdings(current_price=[32.9, 130.0, 60.0, 99.0])   # nothing at a step or zone
    rows, report = _report(df)
    assert report is None and not (rows["group"] == "buy").any()


def test_watch_list_tickers_are_in_the_report():
    watch = pd.DataFrame([dict(ticker="MSFT", asset_type="Stock", fund_category=None,
                               asset_class=None, normal_pe=33.0, pe_unreliable=False,
                               notes=None, is_active=True, currency="USD",
                               current_price=390.0, eps_trailing=13.0, eps_forward=15.0)])
    df = pa.with_watchlist(_holdings(), watch)
    signals = pa.add_dip_signals(df, ETF_STEPS, ZONES, 5.0, LIMITS)
    rows = report_rows(signals, pa.fund_allocation(_holdings(), TARGETS))
    msft = rows.set_index("ticker").loc["MSFT"]
    assert msft["group"] == "buy" and msft["fund"] == "(watch list)"


def test_report_has_no_holding_values_units_book_prices_or_accounts():
    _, report = _report(_holdings())
    for part in (report["text"], report["html"], report["subject"]):
        assert "Secret Broker" not in part
        assert "123.4567" not in part and "3,703" not in part
        assert "26.53" not in part and "101.17" not in part and "91.11" not in part


def test_credentials_come_from_stdin_and_spaces_are_dropped():
    address, password = read_credentials(io.StringIO("me@example.com\nabcd efgh ijkl mnop\n"))
    assert address == "me@example.com" and password == "abcdefghijklmnop"
    with pytest.raises(ValueError):
        read_credentials(io.StringIO("\n\n"))


def test_email_goes_to_the_same_address_with_text_and_html():
    _, report = _report(_holdings())
    message = make_message(report, "me@example.com")
    assert message["From"] == message["To"] == "me@example.com"
    assert [p.get_content_type() for p in message.iter_parts()] == ["text/plain", "text/html"]
