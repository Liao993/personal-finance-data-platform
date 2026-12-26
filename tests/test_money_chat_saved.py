"""AI Chat conversations: saved answers, suggested follow-ups and your own notes."""
import datetime as dt
import json
from decimal import Decimal

import pandas as pd
import pytest
from backend import chat_backend
from modules.money_chat.answer import Answer
from modules.money_chat.conversation import CardRequest, follow_up, suggestions
from modules.money_chat.knowledge import Card, closest_with_notes, note_cards
from modules.money_chat.local_model import AVERAGE, TOTAL
from modules.money_chat.question import ALL_YEARS, Names, year_period
from modules.money_chat.records import EXPENSE, RecordRequest
from modules.money_chat.reply import last_request
from modules.money_chat.saved import KIND, OLD, read_entry, to_json
from modules.money_chat.semantic import Metric
from modules.money_chat.stocks import PE, StockRequest
from modules.money_chat.understand import Request
from modules.money_chat.worked import Explanation

TODAY = dt.date(2026, 12, 26)
Y2025 = year_period(2025)
METRIC = Metric(name="spent", label="Spent", description="What you spent.", ask="spent", group="Spending",
                page="Home", details=(), format="money", sum_of=None, words=(), share_of_earning=None,
                dimensions={d: d for d in ("category", "fund", "month", "year")}, leave_out=())
METRICS = {"spent": METRIC}
CARD = Card("spent", "How spending is calculated", ("How?",), "Added up.", "MONEY_RULES.md",
            also=("spent",))
STOCK_CARDS = [Card(name, name, ("?",), "...", "x") for name in ("buy_signals", "eps", "pe_ratio")]
REQUESTS = [
    Request("spent", TOTAL, (Y2025,), {"category": ("Grocery",)}),
    Request("spent", "month", (ALL_YEARS,)), Request("spent", AVERAGE, (Y2025,)),
    RecordRequest((EXPENSE,), words=("bakery",), period=Y2025),
    RecordRequest((EXPENSE,), words=("bakery",), each="year", amounts=(1.5, None)),
    CardRequest(CARD, (Y2025,), (("category", ("Grocery",)),)), StockRequest(PE, ("AAA",)),
]


@pytest.mark.parametrize("request_", REQUESTS)
def test_every_request_survives_the_database(request_):
    text = json.dumps(to_json({"text": "x", "request": request_}), allow_nan=False)
    assert read_entry(json.loads(text)) == {"text": "x", "request": request_}


def test_answers_survive_the_database():
    table = pd.DataFrame({"Month": ["2025-01", "2025-02"], "Spent": [10.5, float("nan")]})
    entry = {"answer": Answer("Spent", "2025", [("2025", "$10.50")], table=table, sql=["SELECT 1"]),
             "card": Explanation(CARD, (Y2025,), table=table), "seconds": 0.2}
    back = read_entry(json.loads(json.dumps(to_json(entry), allow_nan=False)))
    assert back["answer"].values == [("2025", "$10.50")] and back["card"].card == CARD
    assert back["answer"].table["Spent"].iloc[0] == 10.5 and pd.isna(back["answer"].table["Spent"].iloc[1])
    assert read_entry(to_json({"n": Decimal("1.10")})) == {"n": Decimal("1.10")}


@pytest.mark.parametrize("content", [
    {"answer": {KIND: "Answer", "old_field": 1}}, {"answer": {KIND: "os.system", "command": "x"}}])
def test_an_unknown_saved_answer_becomes_a_text(content):
    assert read_entry(content) == {"text": OLD}


@pytest.mark.parametrize("request_", REQUESTS)
def test_every_suggested_follow_up_is_understood(request_):
    asks = suggestions(request_, METRICS)
    assert asks
    for ask in asks:
        found = follow_up(ask, request_, Names(), METRICS, [CARD, *STOCK_CARDS], TODAY)
        assert found is not None and found != request_, ask


def test_conversation_goes_on_after_a_number_was_removed():
    entries = [{"text": "q"}, {"request": Request("gone")}]
    assert last_request(entries, METRICS) is None
    assert last_request([{"request": REQUESTS[0]}, {"text": "no answer"}], METRICS) == REQUESTS[0]


def test_your_note_is_found_beside_the_written_cards(monkeypatch):
    from modules.money_chat import knowledge
    notes = note_cards([(7, "What is my rule for new money?", "Furthest below target.")])

    class Fake:
        def __init__(self, card, close):
            self.found = [(card, close)]

        def closest(self, question, most):
            return list(self.found)

    monkeypatch.setattr(knowledge, "get_finder", lambda: Fake(CARD, 0.7))
    monkeypatch.setattr(knowledge, "_note_finder", lambda cards: Fake(cards[0], 0.9))
    found = closest_with_notes("my rule for new money", notes)
    assert [card.source for card, _ in found] == ["Your own note", "MONEY_RULES.md"]
    assert closest_with_notes("my rule", ()) == [(CARD, 0.7)]


def test_title_is_the_first_question_cut_at_a_word():
    assert chat_backend.title_from("  My  funds ") == "My funds"
    title = chat_backend.title_from("How much did I spend on groceries and gas in 2025?")
    assert title == "How much did I spend on groceries and…" and len(title) <= 80


def test_a_sixth_conversation_is_refused_not_deleted(monkeypatch):
    seen = []
    monkeypatch.setattr(chat_backend, "_run", lambda sql, params=(): seen.append(sql) or [])
    with pytest.raises(chat_backend.ChatStoreError, match="Delete one"):
        chat_backend.start_conversation("x")
    assert not any("DELETE" in sql for sql in seen)
