"""AI Chat, stock questions: read by rules, answered with the Portfolio page's
own signals."""
from pathlib import Path

import pandas as pd
import pytest
import yaml
from modules.money_chat.local_model import load_examples
from modules.money_chat.stocks import (
    EPS,
    PE,
    SIGNAL,
    StockRequest,
    answer_stocks,
    read_stock_question,
)
from utils import portfolio_allocation as pa

TICKERS = {"AAA": "Alpha Widgets Inc.", "BB.TO": "Beta Bank of Canada", "FUND.TO": "Sample Index ETF",
           "COST": "Costly Wholesale Corp."}
CHAT = Path(__file__).resolve().parents[1] / "app" / "modules" / "money_chat"


@pytest.mark.parametrize("question, topic, tickers", [
    ("What is the EPS of AAA?", EPS, ("AAA",)),
    ("alpha widgets earnings per share", EPS, ("AAA",)),
    ("aaa eps", EPS, ("AAA",)),
    ("P/E of BB.TO", PE, ("BB.TO",)),
    ("What is the pe ratio of beta?", PE, ("BB.TO",)),
    ("Show the P/E of all my stocks", PE, ()),
    ("Is AAA a buy?", SIGNAL, ("AAA",)),
    ("Should I buy AAA or BB?", SIGNAL, ("AAA", "BB.TO")),
    ("Which stocks should I buy?", SIGNAL, ()),
    ("any buy signals today?", SIGNAL, ()),
    ("Which ETFs are cheap now?", SIGNAL, ()),
    ("How is AAA doing?", None, ("AAA",)),
])
def test_reads_stock_questions(question, topic, tickers):
    request = read_stock_question(question, TICKERS)
    assert (request.topic, request.tickers, request.unknown) == (topic, tickers, "")


@pytest.mark.parametrize("question", [
    "Should I buy a new car?", "What did the trip cost?", "How much did I spend on groceries?",
    "How much did I invest in stocks in 2025?", "dividend income in 2025",
    "Which was the cheapest trip?",
])
def test_leaves_money_questions_to_the_metrics(question):
    assert read_stock_question(question, TICKERS) is None


def test_no_money_question_of_the_model_is_taken():
    sets = yaml.safe_load((CHAT / "test_questions.yml").read_text())
    asked = [q["ask"] for s in sets for q in s["questions"]] + [ask for ask, _ in load_examples()]
    assert [q for q in asked if read_stock_question(q, TICKERS)] == []


def test_unknown_name_past_and_follow_up():
    assert read_stock_question("EPS of ZZTOP", TICKERS).unknown == "ZZTOP"
    assert read_stock_question("EPS of AAA in 2024", TICKERS).past
    before = StockRequest(EPS, ("AAA",))
    assert read_stock_question("and BB?", TICKERS, before) == StockRequest(EPS, ("BB.TO",))
    assert read_stock_question("and its P/E?", TICKERS, before) == StockRequest(PE, ("AAA",))


def _signals():
    base = dict(units=1, currency="CAD", fund_category="Growth", asset_class="Equity",
                market_value_cad=1.0, price_date="2026-01-05", eps_as_of="2026-01-05",
                eps_growth_pct=5.0, avg_book_price=None)
    holdings = pd.DataFrame([
        dict(base, ticker="AAA", asset_type="Stock", current_price=80.0, eps_trailing=5.0,
             eps_forward=5.0, normal_pe_5y=20.0, high_52w=100.0),
        dict(base, ticker="BB.TO", asset_type="Stock", current_price=100.0, eps_trailing=5.0,
             eps_forward=5.0, normal_pe_5y=16.0, high_52w=110.0),
        dict(base, ticker="FUND.TO", asset_type="ETF", current_price=85.0, eps_trailing=None,
             eps_forward=None, normal_pe_5y=None, high_52w=100.0),
    ])
    # Only another ticker is on the watch list.
    watch = pd.DataFrame([dict(ticker="ZZ", asset_type="Stock", fund_category=None,
                               asset_class=None, normal_pe=None, pe_unreliable=False, notes=None,
                               is_active=False),
                          dict(ticker="BB.TO", asset_type="Stock", fund_category=None,
                               asset_class=None, normal_pe=None, pe_unreliable=False, notes=None,
                               is_active=True)])
    return pa.add_dip_signals(pa.with_watchlist(holdings, watch), [(8, 20), (10, 25)],
                              [(0, 20), (10, 25), (20, 30)], None)


def test_a_stock_not_on_the_watch_list_still_gets_its_signal():
    row = _signals().set_index("ticker").loc["AAA"]
    assert row["quality"] == pa.PASS
    assert row["dip_action"].startswith("Strong buy")


def test_one_ticker_repeats_the_figures_of_the_page():
    signals = _signals()
    eps = answer_stocks(StockRequest(EPS, ("AAA",)), signals)
    assert eps.values == [("", "$5.00")] and "fetched 2026-01-05" in eps.about
    assert answer_stocks(StockRequest(PE, ("AAA",)), signals).values == [("", "16.0 (forward)")]
    signal = answer_stocks(StockRequest(SIGNAL, ("AAA",)), signals)
    assert signal.values[0][1] == signals.set_index("ticker").loc["AAA", "dip_action"]
    assert "This follows your own rule. It is not advice." in signal.lines


def test_list_puts_buys_first():
    result = answer_stocks(StockRequest(SIGNAL), _signals())
    assert result.values == [("", "2 at a buy price")]
    assert result.table["Ticker"].tolist() == ["AAA", "FUND.TO", "BB.TO"]


def test_etfs_have_no_eps_and_selling_has_no_signal():
    signals = _signals()
    assert "52-week high" in answer_stocks(StockRequest(EPS, kind="ETF"), signals)
    assert answer_stocks(StockRequest(PE, ("FUND.TO",)), signals).values == [
        ("", "Not used for ETFs")]
    sell = answer_stocks(read_stock_question("should I sell AAA", TICKERS), signals)
    assert any("no sell signal" in line for line in sell.lines)
