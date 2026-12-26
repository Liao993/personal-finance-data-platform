"""From a question to a chat entry: {"text"}, or {"answer" or "card", "request"}."""
from __future__ import annotations

import datetime as dt
import os
import time
from zoneinfo import ZoneInfo

import psycopg2  # type: ignore
from backend.chat_backend import ChatStoreError, notes
from backend.portfolio_signals import load_signals
from modules.money_chat.answer import NoAnswer, answer
from modules.money_chat.conversation import CardRequest
from modules.money_chat.forecast import ForecastRequest, answer_forecast
from modules.money_chat.knowledge import (
    all_cards,
    closest_with_notes,
    get_finder,
    note_cards,
)
from modules.money_chat.local_model import get_picker
from modules.money_chat.market import MarketRequest, answer_market
from modules.money_chat.names import read_all_names, read_tickers
from modules.money_chat.portfolio import PortfolioRequest, answer_portfolio
from modules.money_chat.records import RecordRequest, answer_records
from modules.money_chat.route import NotFound, Tools, route
from modules.money_chat.semantic import SemanticLayerMissing, get_semantic_layer
from modules.money_chat.stocks import StockRequest, answer_stocks
from modules.money_chat.understand import Request
from modules.money_chat.worked import explain
from utils.local_model import LocalAIUnavailable
from utils.marts import MISSING_MESSAGE

NOT_FOUND = ("I can't answer that with the numbers in this app. Open **What can I ask?** for "
             "what I know, or try other words.")
NO_MODELS = ("The chat's AI models are not all installed on this computer yet. Run "
             "`./prod.sh get-ai-model` once (on dev: `./dev.sh get-ai-model`).")


def today() -> dt.date:
    return dt.datetime.now(ZoneInfo(os.environ.get("APP_TIMEZONE") or "America/Toronto")).date()


def _tools() -> Tools:
    layer = get_semantic_layer()
    try:
        cards = get_finder().cards
        own = note_cards(notes())

        def closest(question):
            return closest_with_notes(question, own)
    except LocalAIUnavailable:  # numbers still work; the page says what is missing
        cards, closest = all_cards(layer.metrics), None
    return Tools(layer.metrics, read_all_names(), read_tickers(), cards,
                 lambda text, choices: get_picker().pick(text, choices), closest)


def last_request(entries: list[dict], metrics) -> object | None:
    """What the conversation is about now. A number that no longer exists is forgotten."""
    request = next((e["request"] for e in reversed(entries) if e.get("request")), None)
    if isinstance(request, (Request, ForecastRequest)) and request.metric and request.metric not in metrics:
        return None
    if isinstance(request, CardRequest) and not set(request.card.metrics) <= set(metrics):
        return None
    return request


def reply(question: str, entries: list[dict]) -> dict:
    start = time.monotonic()
    entry = _reply(question, entries)
    return {**entry, "question": question, "seconds": round(time.monotonic() - start, 2)}


def _reply(question: str, entries: list[dict]) -> dict:
    try:
        tools = _tools()
        found = route(question, tools, today(), last_request(entries, tools.metrics))
        if isinstance(found, NotFound):
            return {"text": NOT_FOUND, "maybe": list(found.maybe)}
        if isinstance(found, CardRequest):
            return {"card": explain(found.card, found.periods, get_semantic_layer(),
                                    dict(found.filters)), "request": found}
        if isinstance(found, StockRequest):
            result = answer_stocks(found, load_signals()["signals"])
        elif isinstance(found, ForecastRequest):
            result = answer_forecast(found, get_semantic_layer(), today())
        elif isinstance(found, MarketRequest):
            result = answer_market(found)
        elif isinstance(found, PortfolioRequest):
            result = answer_portfolio(found, load_signals())
        elif isinstance(found, RecordRequest):
            result = answer_records(found)
        else:
            result = answer(found, get_semantic_layer())
        if isinstance(result, str):
            return {"text": result.replace("$", "\\$"), "request": found}
        return {"answer": result, "request": found}
    except LocalAIUnavailable:
        return {"text": NO_MODELS}
    except SemanticLayerMissing:
        return {"text": MISSING_MESSAGE}
    except (NoAnswer, ChatStoreError, RuntimeError, ValueError, psycopg2.Error) as error:
        return {"text": f"I couldn't work that out: {error}"}
