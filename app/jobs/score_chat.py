"""Score AI Chat: does a question reach the right number, explanation or search?

Run by `./dev.sh chat-score` after a change to the examples, the metrics' `ask`
words or the model. It uses invented names, needs no database, and never
prints a real one.
"""
from __future__ import annotations

import datetime as dt
import sys
import time
from pathlib import Path

import yaml
from modules.money_chat.conversation import CardRequest, periods_of
from modules.money_chat.forecast import ForecastRequest
from modules.money_chat.knowledge import get_finder
from modules.money_chat.local_model import NONE, TOTAL, get_picker
from modules.money_chat.market import MarketRequest
from modules.money_chat.portfolio import PortfolioRequest
from modules.money_chat.question import Names
from modules.money_chat.records import RecordRequest
from modules.money_chat.route import NotFound, Tools, route
from modules.money_chat.semantic import get_semantic_layer
from modules.money_chat.stocks import StockRequest
from modules.money_chat.understand import Request
from utils.funds import DEFAULT_NAMES

CHAT = Path(__file__).resolve().parents[1] / "modules" / "money_chat"
TODAY = dt.date(2026, 12, 22)
NAMES = Names(
    categories={"Grocery": "grocery", "Food Outside": "food_outside", "Gas": "gas", "Car": "car",
                "Gifts": "gifts", "Donation": "donation", "Clothing": None, "Technology": None,
                "Others": None},
    funds={DEFAULT_NAMES["travel"]: "short_term", DEFAULT_NAMES["retirement"]: "long_term",
           DEFAULT_NAMES["medium_term"]: "medium_term", DEFAULT_NAMES["emergency"]: "emergency",
           DEFAULT_NAMES["house"]: "house", "Family Support": "family", "Loans out": "loans"},
    sources=("Salary", "Tax refund", "Dividend"), payers=("Company A",),
    trips=("Vancouver-072024", "Montreal-122025", "Ottawa-042024"),
    travel_categories=("Hotel", "Food"), accounts=("Main Chequing",),
    stores=("sobeys downtown", "corner bakery", "new laptop", "dentist checkup"),
)


TICKERS = {"AAA": "Alpha Widgets Inc.", "BB.TO": "Beta Bank of Canada", "FUND.TO": "Sample Index ETF"}


def _tools() -> Tools:
    return Tools(get_semantic_layer().metrics, NAMES, TICKERS, get_finder().cards,
                 get_picker().pick, get_finder().closest)


def _said(found) -> str:
    """What the chat chose, in the words of the question files."""
    if isinstance(found, Request):
        return f"{found.metric} | {found.show}"
    if isinstance(found, CardRequest):
        return f"card {found.card.id}"
    if isinstance(found, ForecastRequest):
        return "what changed" if found.changes else f"estimate {found.metric or 'overview'}"
    if isinstance(found, MarketRequest):
        return found.topic
    if isinstance(found, PortfolioRequest):
        return f"portfolio {found.topic}"
    return {NotFound: NONE, RecordRequest: "records", StockRequest: "stocks"}[type(found)]


def _numbers(group: dict) -> list[tuple[str, str]]:
    return [(q["ask"], NONE if q["metric"] == NONE else f"{q['metric']} | {q.get('show', TOTAL)}")
            for q in group["questions"]]


def _cards(group: dict) -> list[tuple[str, str]]:
    return [(q["ask"], q["card"] if q["card"] in (NONE, "number") else f"card {q['card']}")
            for q in group["questions"]]


def _others(group: dict) -> list[tuple[str, str]]:
    return [(q["ask"], q["answer"]) for q in group["questions"]]


def _state(found) -> dict:
    """What a conversation file checks after each question."""
    periods = periods_of(found)
    names = [n for _, values in _filters(found) for n in values]
    return {"is": _said(found), "when": " vs ".join(p.label for p in periods),
            "names": ", ".join(names) or " ".join(getattr(found, "words", ()))}


def _filters(found) -> list:
    if isinstance(found, RecordRequest):
        return list(found.names)
    filters = getattr(found, "filters", ())
    return list(filters.items() if isinstance(filters, dict) else filters)


def score_conversations(tools: Tools) -> None:
    right = asked = 0
    for talk in yaml.safe_load((CHAT / "conversation_questions.yml").read_text()):
        before = None
        for turn in talk["turns"]:
            found = route(turn["ask"], tools, TODAY, before)
            state, asked = _state(found), asked + 1
            wrong = {k: state[k] for k in ("is", "when", "names") if k in turn and turn[k] != state[k]}
            right += not wrong
            if wrong:
                print(f"  WRONG  {talk['talk']}: {turn['ask']}\n         got {wrong}")
            before = found
    print(f"Conversations: {right} of {asked} questions understood")


def main() -> int:
    tools, seconds = _tools(), []
    for title, file, read in (("Numbers", "test_questions.yml", _numbers),
                              ("Explanations", "knowledge_questions.yml", _cards),
                              ("Records, stocks, portfolio, estimates, rates", "route_questions.yml", _others)):
        for group in yaml.safe_load((CHAT / file).read_text()):
            questions, right = read(group), 0
            for ask, wanted in questions:
                start = time.perf_counter()
                found = route(ask, tools, TODAY)
                seconds.append(time.perf_counter() - start)
                got = _said(found)
                good = isinstance(found, Request) if wanted == "number" else got == wanted
                right += good
                if not good:
                    print(f"  WRONG  {ask}\n         wanted {wanted}, got {got}")
            print(f"{title}, {group['set']}: {right} of {len(questions)} right")
    score_conversations(tools)
    seconds.sort()
    print(f"Time per question: half within {seconds[len(seconds) // 2]:.2f} s, "
          f"slowest {seconds[-1]:.2f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
