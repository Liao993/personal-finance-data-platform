"""AI Chat portfolio questions: read by rules, figures equal the Dashboard's."""
from pathlib import Path

import pandas as pd
import pytest
import yaml
from modules.money_chat import portfolio
from modules.money_chat.portfolio import (
    BIGGEST,
    GAIN,
    NEW_MONEY,
    TARGET,
    VALUE,
    PortfolioRequest,
    answer_portfolio,
    follow_up_portfolio,
    read_portfolio_question,
    split_new_money,
)
from modules.money_chat.question import Names
from utils.portfolio_allocation import fund_allocation, gain_summary

CHAT = Path(__file__).resolve().parents[1] / "app" / "modules" / "money_chat"
NAMES = Names(funds={"Later Fund": "long_term", "Rainy Fund": "emergency"})
HOLDINGS = pd.DataFrame([
    ("AAA", "Later Fund", "Stocks", "TFSA", 600.0, 500.0, 100.0, False),
    ("BBB", "Later Fund", "Bonds", "RRSP", 400.0, 450.0, -50.0, False),
    ("CASH", "Rainy Fund", "Cash", "Cash", 250.0, None, None, True),
], columns=["ticker", "fund_category", "asset_class", "account_type", "market_value_cad",
            "book_value_cad", "gain_cad", "is_auto"]).assign(account_name="x", price_date="2025-12-31")
TARGETS = pd.DataFrame([("Later Fund", "Stocks", 80), ("Later Fund", "Bonds", 20)],
                       columns=["fund_category", "asset_class", "target_pct"])
SIGNALS = {"holdings": HOLDINGS, "allocation": fund_allocation(HOLDINGS, TARGETS)}


@pytest.mark.parametrize("question, wanted", [
    ("What is my portfolio worth?", PortfolioRequest(VALUE)),
    ("portfolio value by account type", PortfolioRequest(VALUE, by="account_type")),
    ("What are my TFSA investments worth?", PortfolioRequest(VALUE, account_type="TFSA")),
    ("How much have I gained on my investments?", PortfolioRequest(GAIN)),
    ("Am I on target?", PortfolioRequest(TARGET)),
    ("Where should 1000 dollars of new money go?", PortfolioRequest(NEW_MONEY, amount=1000)),
    ("I have $2,500 to invest, how do I split it?", PortfolioRequest(NEW_MONEY, amount=2500)),
    ("where should I put 3k in Later Fund", PortfolioRequest(NEW_MONEY, funds=("Later Fund",), amount=3000)),
    ("What are my biggest holdings?", PortfolioRequest(BIGGEST)),
    ("What was my portfolio worth in 2024?", PortfolioRequest(VALUE, past=True)),
])
def test_reads_portfolio_questions(question, wanted):
    assert read_portfolio_question(question, NAMES) == wanted


@pytest.mark.parametrize("question", [
    "What is rebalancing?", "How is my gain calculated?", "Which stocks should I buy?",
    "How much did I put in my retirement fund in 2025?", "How often should I rebalance?",
    "What is my rule for new money?", "How much did I spend on stocks?",
])
def test_leaves_other_questions_alone(question):
    assert read_portfolio_question(question, NAMES) is None


def test_no_question_for_a_number_or_a_card_is_taken():
    for file in ("test_questions.yml", "knowledge_questions.yml"):
        asked = [q["ask"] for s in yaml.safe_load((CHAT / file).read_text()) for q in s["questions"]]
        assert [q for q in asked if read_portfolio_question(q, NAMES)] == []


def test_value_and_gain_equal_the_dashboard():
    value = answer_portfolio(PortfolioRequest(VALUE), SIGNALS)
    assert value.values == [("", "$1,250.00")]
    assert value.table.values.tolist()[0] == ["Stocks", "$600.00", "48.00%"]
    gain = answer_portfolio(PortfolioRequest(GAIN), SIGNALS)
    assert gain.values == [("", f"${gain_summary(HOLDINGS)['gain']:.2f}")]
    assert gain.table["Holding"].tolist() == ["AAA", "BBB"]
    tfsa = answer_portfolio(PortfolioRequest(VALUE, account_type="TFSA"), SIGNALS)
    assert tfsa.values == [("", "$600.00")]
    past = answer_portfolio(PortfolioRequest(VALUE, past=True), SIGNALS)
    assert "no history" in past.lines[0]


def test_target_answer_says_what_is_off():
    result = answer_portfolio(PortfolioRequest(TARGET), SIGNALS)
    assert result.values == [("", "Off target")]
    assert result.table["To reach it"].tolist() == ["Sell $200.00", "Buy $200.00"]
    assert "No target set: Rainy Fund" in result.lines
    assert "No target %" in answer_portfolio(PortfolioRequest(TARGET, funds=("Rainy Fund",)), SIGNALS)


def test_new_money_goes_to_what_is_behind_and_adds_up():
    rows = SIGNALS["allocation"][SIGNALS["allocation"]["fund"] == "Later Fund"]
    assert split_new_money(rows, 200) == {"Stocks": 200.0}   # the example on the card
    parts = split_new_money(rows, 5000.01)
    assert round(sum(parts.values()), 2) == 5000.01 and set(parts) == {"Stocks", "Bonds"}
    # Enough money reaches the plan exactly.
    assert (600 + parts["Stocks"]) / (1000 + 5000.01) == pytest.approx(0.8)
    assert "How much is it?" in answer_portfolio(PortfolioRequest(NEW_MONEY), SIGNALS)
    assert answer_portfolio(PortfolioRequest(NEW_MONEY, amount=200), SIGNALS).values \
        == [("", "Most to Stocks")]


@pytest.mark.parametrize("question, before, wanted", [
    ("by fund", PortfolioRequest(VALUE), PortfolioRequest(VALUE, by="fund_category")),
    ("only Later Fund", PortfolioRequest(TARGET), PortfolioRequest(TARGET, funds=("Later Fund",))),
    ("and 2500 dollars?", PortfolioRequest(NEW_MONEY, amount=1000), PortfolioRequest(NEW_MONEY, amount=2500)),
    ("what is my Later Fund balance", PortfolioRequest(VALUE), None),
    ("How much did I spend in total last month?", PortfolioRequest(VALUE), None),
])
def test_follow_ups(question, before, wanted):
    assert follow_up_portfolio(question, before, NAMES) == wanted


@pytest.mark.parametrize("topic", portfolio.CARDS)
def test_every_button_is_understood(topic):
    import datetime as dt

    from modules.money_chat.conversation import follow_up
    from modules.money_chat.knowledge import read_cards
    before = PortfolioRequest(topic, amount=1000 if topic == NEW_MONEY else None)
    for ask in portfolio.suggestions(before):
        assert follow_up(ask, before, NAMES, {}, read_cards(), dt.date(2026, 12, 26)), ask
