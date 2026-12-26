"""Decide who answers a question. The first that fits wins:

1. follow-up    it only changes the answer before  conversation.py
2. explanation  a card, found by meaning           knowledge.py + worked.py
3. records      single rows with their ID          records.py
4. stocks       EPS, P/E, buy signals              stocks.py
   portfolio    value, gain, targets, new money    portfolio.py (asked before 2)
   estimate     next year, what went up most       forecast.py (asked before 2)
   market       interest rate, inflation, US dollar market.py (asked before 2)
5. metric       a number from the semantic layer   understand.py + answer.py
6. explanation  again, less strict, before "I can't answer that"

No step lets a model write an amount or SQL. route() only reads the question, so
`./dev.sh chat-score` can test it without a database.
"""
from __future__ import annotations

import datetime as dt
import re
from collections.abc import Callable
from dataclasses import dataclass, replace

from modules.money_chat.conversation import CardRequest, follow_up, keep_period
from modules.money_chat.forecast import ForecastRequest, read_forecast_question
from modules.money_chat.knowledge import (
    CLOSE,
    LIKELY,
    VERY_CLOSE,
    Card,
    fits,
    looks_like_number,
    wants_explanation,
)
from modules.money_chat.market import MarketRequest, read_market_question
from modules.money_chat.portfolio import PortfolioRequest, read_portfolio_question
from modules.money_chat.question import (
    ALL_YEARS,
    Names,
    read_names,
    read_periods,
    year_period,
)
from modules.money_chat.records import RecordRequest, read_ids, read_record_question
from modules.money_chat.semantic import Metric
from modules.money_chat.stocks import StockRequest, read_stock_question
from modules.money_chat.understand import Request, understand
from utils.local_model import LocalAIUnavailable


@dataclass(frozen=True)
class NotFound:
    """Nothing fits; the closest questions the app can explain."""

    maybe: tuple[str, ...] = ()


Found = (CardRequest | ForecastRequest | MarketRequest | PortfolioRequest | RecordRequest | StockRequest
         | Request | NotFound)


@dataclass
class Tools:
    """What route() needs; the tests and the score pass invented ones."""

    metrics: dict[str, Metric]
    names: Names
    tickers: dict[str, str | None]
    cards: list[Card]
    pick: Callable                                      # MetricPicker.pick
    closest: Callable[[str], list[tuple[Card, float]]] | None  # Finder.closest; None = not installed


def _card(found: list[tuple[Card, float]], question: str, tools: Tools, today: dt.date) -> CardRequest:
    card = found[0][0]
    periods = tuple(read_periods(question, today))
    filters = read_names(question, tools.names) if card.metrics else {}
    if not fits(card, filters, tools.metrics):
        filters = {}
    return CardRequest(card, periods or ((ALL_YEARS if card.all_years else year_period(today.year)),),
                       tuple(filters.items()),
                       tuple(other.ask[0] for other, close in found[1:] if close >= CLOSE))


def route(question: str, tools: Tools, today: dt.date, before: Found | None = None) -> Found:
    if isinstance(before, NotFound):
        before = None
    by_id = read_ids(question)
    if by_id:  # an ID is exact, so it goes before everything that reads meaning
        return same_list(by_id, before)
    found = follow_up(question, before, tools.names, tools.metrics, tools.cards, today)
    return found or keep_period(_fresh(question, tools, today, before), question, before, today)


def same_list(by_id: RecordRequest, before: Found | None) -> RecordRequest:
    """"What about ID 123?" after an income is about an income too."""
    if len(by_id.kinds) > 1 and isinstance(before, RecordRequest) and len(before.kinds) == 1:
        return replace(by_id, kinds=before.kinds)
    return by_id


def _fresh(question: str, tools: Tools, today: dt.date, before: Found | None) -> Found:
    portfolio = read_portfolio_question(question, tools.names)
    if portfolio:
        return portfolio
    forecast = read_forecast_question(question, tools.metrics, tools.names, tools.pick, today)
    if forecast:
        return forecast
    market = read_market_question(question)
    if market:
        return market
    explain = wants_explanation(question)
    stock = read_stock_question(question, tools.tickers)
    # "What does P/E mean?" is an explanation; "Why is AAA a buy?" and "Which stocks should
    # I buy?" are about the stocks you have.
    mine = stock and (stock.tickers or re.match(r"(which|any|what (stocks?|etfs?))\b",
                                                question.lower().strip()))
    if explain and not mine and tools.closest is None:
        raise LocalAIUnavailable("The local AI search model is not installed.")
    if explain and not mine:
        found = tools.closest(question)
        if found[0][1] >= CLOSE:
            return _card(found, question, tools, today)

    records = read_record_question(question, tools.names, today)
    if records:
        return records
    if isinstance(before, StockRequest):
        stock = read_stock_question(question, tools.tickers, before) or stock
    if stock:
        return stock

    maybe = tools.closest(question) if tools.closest else []
    if maybe and maybe[0][1] >= VERY_CLOSE and not looks_like_number(question):
        return _card(maybe, question, tools, today)
    request = understand(question, tools.metrics, tools.names, tools.pick, today)
    if request:
        return request
    # "How much tax will I pay?" wants an amount; a text about estimates is no answer.
    amount = re.search(r"\bhow (much|many)\b", question.lower()) and maybe and not maybe[0][0].metrics
    if maybe and maybe[0][1] >= LIKELY and not amount:
        return _card(maybe, question, tools, today)
    return NotFound(tuple(card.ask[0] for card, _ in maybe))
