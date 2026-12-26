"""Bank of Canada rates: what is sent, what is read, and what AI Chat says."""
import datetime as dt
from decimal import Decimal

import pandas as pd
import pytest
import requests
from jobs import get_market_data
from modules.money_chat.market import (
    DOLLAR,
    INFLATION,
    NOT_YET,
    RATE,
    MarketRequest,
    answer_market,
    read_market_question,
)

ANSWER = {"terms": {}, "observations": [
    {"d": "2025-11-01", "V41690973": {"v": "150.0"}},
    {"d": "2026-11-02", "V39079": {"v": "2.00"}, "FXUSDCAD": {"v": "1.3500"}, "V80691311": {"v": ""}},
    {"d": "2026-11-04", "V80691311": {"v": "4.20"}}]}
RATES = pd.DataFrame([
    ("policy_rate", dt.date(2026, 11, 2), 2.0, dt.date(2025, 11, 2), 3.0, -33.33),
    ("prime_rate", dt.date(2026, 11, 4), 4.2, None, None, None),
    ("cpi", dt.date(2026, 11, 1), 153.0, dt.date(2025, 11, 1), 150.0, 2.0),
    ("usd_cad", dt.date(2026, 11, 2), 1.35, None, None, None),
], columns=["series", "date", "value", "date_year_before", "value_year_before", "change_pct"])


def test_reads_only_what_was_published():
    assert get_market_data.parse(ANSWER) == [
        ("cpi", dt.date(2025, 11, 1), Decimal("150.0")), ("policy_rate", dt.date(2026, 11, 2), Decimal("2.00")),
        ("usd_cad", dt.date(2026, 11, 2), Decimal("1.3500")), ("prime_rate", dt.date(2026, 11, 4), Decimal("4.20"))]


def test_the_request_holds_only_public_series_and_a_date(monkeypatch):
    sent = {}

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return ANSWER

    monkeypatch.setattr(requests, "get", lambda url, **kw: sent.update(url=url, **kw) or Response())
    assert len(get_market_data.fetch(dt.date(2026, 12, 26))) == 4
    assert sent == {"url": "https://www.bankofcanada.ca/valet/observations/V39079,V80691311,V41690973,FXUSDCAD/json",
                    "params": {"start_date": "2024-10-17"}, "timeout": 30}


def test_a_failed_download_saves_nothing_and_never_raises(monkeypatch):
    saved = []
    monkeypatch.setattr(get_market_data, "save", saved.append)
    monkeypatch.setattr(get_market_data, "fetch", lambda today: [("cpi", today, Decimal(1))])
    assert "FAILED" in get_market_data.update_rates()

    def offline(today):
        raise requests.ConnectionError("no network")

    monkeypatch.setattr(get_market_data, "fetch", offline)
    assert "FAILED" in get_market_data.update_rates() and saved == []


@pytest.mark.parametrize("question, topic", [
    ("What is the interest rate now?", RATE), ("prime rate", RATE), ("What is the inflation rate?", INFLATION),
    ("How high is inflation now?", INFLATION), ("USD to CAD", DOLLAR), ("What is the exchange rate?", DOLLAR),
])
def test_reads_market_questions(question, topic):
    assert read_market_question(question) == MarketRequest(topic)


@pytest.mark.parametrize("question", [
    "What is inflation?", "What is my saving rate?", "Which exchange rate does the portfolio use?",
    "What is my mortgage interest rate?", "How much did I spend?",
])
def test_leaves_other_questions_alone(question):
    assert read_market_question(question) is None


def test_answers_name_the_source_and_the_day():
    def read(sql):
        return RATES

    rate = answer_market(MarketRequest(RATE), read)
    assert rate.values == [("", "2.00%")] and "a year before 3.00%" in rate.lines[0]
    assert "Bank of Canada" in rate.meaning and "2026-11-02" in rate.about
    assert answer_market(MarketRequest(INFLATION), read).values == [("", "2.00%")]
    assert answer_market(MarketRequest(DOLLAR), read).values == [("", "$1.3500")]
    assert answer_market(MarketRequest(RATE), lambda sql: pd.DataFrame()) == NOT_YET
