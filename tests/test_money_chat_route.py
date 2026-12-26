"""AI Chat without a model or a database: explanations, single records, and
conversations. The models' own score is `./dev.sh chat-score`."""
import datetime as dt
from decimal import Decimal
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml
from modules.money_chat import knowledge, worked
from modules.money_chat.conversation import CardRequest, follow_up, keep_period
from modules.money_chat.knowledge import Card, Finder, read_cards, wants_explanation
from modules.money_chat.local_model import TOTAL
from modules.money_chat.market import MarketRequest
from modules.money_chat.question import ALL_YEARS, Names, month_period, year_period
from modules.money_chat.records import (
    EXPENSE,
    INCOME,
    TRANSACTION,
    RecordRequest,
    answer_records,
    read_ids,
    read_record_question,
)
from modules.money_chat.route import NotFound, Tools, route
from modules.money_chat.semantic import Metric
from modules.money_chat.stocks import StockRequest
from modules.money_chat.understand import Request
from utils.local_model import LocalAIUnavailable

ROOT = Path(__file__).resolve().parents[1]
CHAT = ROOT / "app" / "modules" / "money_chat"
TODAY = dt.date(2026, 12, 26)
Y2024, Y2025 = year_period(2024), year_period(2025)
NAMES = Names(categories={"Grocery": "grocery", "Gas": "gas", "Food Outside": "food_outside"},
              funds={"Trip Fund": "short_term"}, sources=("Salary",),
              trips=("Ottawa-042024",), stores=("corner bakery", "new laptop"))


def make_metric(name, dims=(), formula=(), group="Spending"):
    return Metric(name=name, label=name.replace("_", " ").capitalize(), description=f"What {name} is.",
                  ask=name, group=group, page="Home", details=(), format="money", sum_of=None, words=(),
                  share_of_earning=None, dimensions={d: d for d in (*dims, "month", "year")},
                  leave_out=(), formula=formula)


METRICS = {m.name: m for m in (
    make_metric("earning", dims=("source",), group="Money in"), make_metric("spent"),
    make_metric("saved", formula=(("+", "earning"), ("-", "spent"))),
    make_metric("category_spending", dims=("category",)),
)}
SAVED = Card("saved", "How saving is calculated", ("How is saving calculated?",), "Earning minus spending.",
             "MONEY_RULES.md", sum=(("+", "earning"), ("-", "spent"), ("=", "saved")),
             story="In {period} you saved {saved}.")
OTHER = Card("refund", "How to record a refund", ("How do I record a refund?",), "Change it.", "Admin")


def tools(close=0.9, card=SAVED, metric="category_spending"):
    return Tools(METRICS, NAMES, {"AAA": "Alpha Widgets"}, [SAVED, OTHER],
                 lambda text, choices: next((c for c in choices if c.metric == metric), choices[0]),
                 lambda text: [(card, close), (OTHER, 0.5)])


# --- the cards you edit --------------------------------------------------------

def _yaml_metrics():
    path = ROOT / "dbt/budget_project/models/semantic/semantic_layer.yml"
    return {m["name"] for m in yaml.safe_load(path.read_text())["metrics"]}


def test_cards_are_complete_and_point_to_things_that_exist():
    cards, metrics = read_cards(), _yaml_metrics()
    rules = (ROOT / "MONEY_RULES.md").read_text()
    assert len({c.id for c in cards}) == len(cards)
    for card in cards:
        assert card.ask and card.answer.strip() and card.source, card.id
        assert set(card.metrics) <= metrics, card.id
        assert not card.sum or card.sum[-1][0] == "=", card.id
        assert card.page is None or (ROOT / "app" / card.page).exists(), card.id
        if card.source.startswith("MONEY_RULES.md, "):
            heading = card.source.removeprefix("MONEY_RULES.md, ")
            assert any(line.startswith("#") and heading in line for line in rules.splitlines()), card.id


def test_exam_questions_name_real_cards_and_are_not_in_the_cards():
    cards = {c.id: c for c in read_cards()}
    asked = {a.lower().rstrip("?") for c in cards.values() for a in c.ask}
    for group in yaml.safe_load((CHAT / "knowledge_questions.yml").read_text()):
        for q in group["questions"]:
            assert q["card"] in {*cards, "none", "number"}, q
            assert q["ask"].lower().rstrip("?") not in asked, q


# --- finding a card ------------------------------------------------------------

class FakeMatcher:
    """Alike = the share of the same words."""

    words = ["saving", "calculated", "refund", "record", "how"]

    def vectors(self, texts):
        rows = np.array([[float(w in t.lower()) for w in self.words] + [0.01] for t in texts])
        return rows / np.linalg.norm(rows, axis=1, keepdims=True)


def test_finder_gives_each_card_once_best_first():
    found = Finder([SAVED, OTHER], FakeMatcher()).closest("record a refund")
    assert [card.id for card, _ in found] == ["refund", "saved"]


@pytest.mark.parametrize("question, wanted", [
    ("How is my saving calculated in 2025?", True), ("What does P/E mean?", True),
    ("How do I record a refund?", True), ("What is rebalancing?", True),
    ("Should I use my TFSA first?", True), ("What is my saving rate?", False),
    ("How much did I spend?", False), ("What was the total for the trip?", False),
])
def test_when_a_question_wants_an_explanation(question, wanted):
    assert wants_explanation(question) is wanted


# --- worked examples -----------------------------------------------------------

class FakeLayer:
    metrics = METRICS

    def sql(self, query):
        return query


def fake_read(query):
    amounts = {"earning": Decimal(100), "spent": Decimal(60), "saved": Decimal(40)}
    return pd.DataFrame([{m: amounts[m] for m in query.metrics}])


def test_worked_example_has_a_column_per_period_and_adds_up():
    result = worked.explain(SAVED, (Y2024, Y2025), FakeLayer(), read=fake_read)
    assert list(result.table) == ["", "Amount", "2024", "2025"]
    assert result.table["2025"].tolist() == ["$100.00", "$60.00", "$40.00"]
    assert result.stories[0] == "In 2024 you saved $40.00."
    assert worked.gaps(SAVED, {"earning": 100, "spent": 60, "saved": 40}) == [0]
    assert worked.gaps(SAVED, {"earning": 100, "spent": 60, "saved": 45}) == [-5]


def test_every_number_can_be_explained_even_without_a_card():
    card = knowledge.card_for(METRICS["saved"], {}, [], METRICS)
    assert card.sum == (("+", "earning"), ("-", "spent"), ("=", "saved"))
    assert knowledge.metric_card(METRICS["spent"]).also == ("spent",)
    assert not knowledge.fits(SAVED, {"category": ("Gas",)}, METRICS)


# --- single records ------------------------------------------------------------

@pytest.mark.parametrize("question, kinds, words, extra", [
    ("give me the id for spending in restaurant A", (EXPENSE,), ("restaurant", "A"), {}),
    ("How much did I spend at Corner Bakery in 2025?", (EXPENSE,), ("Corner", "Bakery"),
     {"period": Y2025}),
    ("how much i spend in corner bakery each year", (EXPENSE,), ("corner", "bakery"), {"each": "year"}),
    ("corner bakery expenses 2024 vs 2025 records", (EXPENSE,), ("corner", "bakery"), {"each": "year"}),
    ("expense 120", (EXPENSE,), (), {"id": 120}),
    ("What was my biggest expense in 2025?", (EXPENSE,), (), {"sort": "Amount", "only": 1}),
    ("the $45.20 expense in March 2025", (EXPENSE,), (),
     {"amounts": (45.2, 45.2), "period": month_period(2025, 3)}),
    ("which expenses were over $1,500", (EXPENSE,), (), {"amounts": (1500.0, None)}),
    ("find the salary record of March 2025", (INCOME,), (), {"names": (("source", ("Salary",)),)}),
    ("show the transaction id of the damage deposit", (TRANSACTION,), ("damage",), {}),
])
def test_reads_questions_for_records(question, kinds, words, extra):
    request = read_record_question(question, NAMES, TODAY)
    assert (request.kinds, request.words) == (kinds, words)
    assert {k: getattr(request, k) for k in extra} == extra


@pytest.mark.parametrize("question", [
    "How much do I spend at restaurants?", "expenses 2025", "Can you delete my last expense?",
    "How much did I spend in total last month?", "Which trip was the most expensive?",
    "How much did I spend on clothes?",
])
def test_leaves_other_questions_alone(question):
    assert read_record_question(question, NAMES, TODAY) is None


def test_no_question_for_a_number_is_taken_for_a_record():
    sets = yaml.safe_load((CHAT / "test_questions.yml").read_text())
    asked = [q["ask"] for s in sets for q in s["questions"]]
    assert [q for q in asked if read_record_question(q, NAMES, TODAY)] == []


def _rows(*dates):
    return pd.DataFrame({
        "id": range(1, len(dates) + 1), "date": [dt.date.fromisoformat(d) for d in dates],
        "items": "Bread", "amount": Decimal("10.50"), "category": "Grocery",
        "source_notes": None, "trip": None, "target_fund_category": None})


def test_record_answers():
    seen = {}

    def read(sql, params=None):
        seen.update(sql=sql, params=params)
        return _rows("2025-02-01", "2025-01-02", "2024-01-02")

    result = answer_records(RecordRequest((EXPENSE,), words=("Bread's", "A")), read)
    assert result.values == [("", "$31.50")] and "Records: 3" in result.lines
    assert list(result.table) == ["ID", "Date", "Item", "Amount", "Category"]
    # The typed words go to the database as values, never into the SQL.
    assert "Bread" not in seen["sql"] and r"\mA\M" in seen["params"]
    assert "ILIKE" in result.sql[0] or "~*" in result.sql[0]  # shown as you would type it
    assert "%s" not in result.sql[0] and "Bread''" in result.sql[0]
    yearly = answer_records(RecordRequest((EXPENSE,), words=("bread",), each="year"), read)
    assert yearly.table.values.tolist() == [["2024", "$10.50", "1"], ["2025", "$21.00", "2"]]


def test_one_record_shows_its_amount_with_the_id_first():
    one = answer_records(RecordRequest((EXPENSE,), id=1), lambda sql, params=None: _rows("2025-02-01"))
    assert one.values == [("", "$10.50")] and one.lines[0].startswith("ID: ") and one.table is None


def test_last_deposit_is_a_deposit():
    found = read_record_question("When was my last deposit?", NAMES, TODAY)
    assert found.types == ("Deposit",) and found.only == 1
    assert read_record_question("When was my last income?", NAMES, TODAY).types == ()


def test_how_many_is_not_searched_for():
    found = read_record_question("What are my 5 biggest expenses in 2025?", NAMES, TODAY)
    assert (found.only, found.words, found.period) == (5, (), Y2025)


def test_nothing_found_suggests_a_close_name():
    def read(sql, params=None):
        return pd.DataFrame({"items": ["Corner Bakery"]}) if sql.startswith("SELECT DISTINCT") else _rows()

    assert "“Corner Bakery”" in answer_records(RecordRequest((EXPENSE,), words=("bakry",)), read)


# --- who answers ---------------------------------------------------------------

def test_route_picks_the_right_kind_of_answer():
    assert route("How is saving calculated?", tools(), TODAY) == CardRequest(SAVED, (year_period(2026),))
    assert isinstance(route("How do I bake bread?", tools(close=0.5, metric="none"), TODAY), NotFound)
    assert isinstance(route("find corner bakery", tools(), TODAY), RecordRequest)
    assert route("Why is AAA a buy?", tools(), TODAY).tickers == ("AAA",)
    assert route("groceries in 2025", tools(close=0.5), TODAY).metric == "category_spending"


def test_numbers_work_without_the_search_model():
    some = tools()
    some.closest = None
    assert route("groceries in 2025", some, TODAY).metric == "category_spending"
    with pytest.raises(LocalAIUnavailable):
        route("How is saving calculated?", some, TODAY)


# --- conversations -------------------------------------------------------------

GROCERIES = Request("category_spending", TOTAL, (Y2025,), {"category": ("Grocery",)})


@pytest.mark.parametrize("question, change", [
    ("and in 2024?", {"periods": (Y2024,)}),
    ("the year before", {"periods": (Y2024,)}),
    ("compare with 2024", {"periods": (Y2024, Y2025)}),
    ("by month", {"show": "month"}),
    ("each year", {"show": "year", "periods": (ALL_YEARS,)}),
    ("what about gas?", {"filters": {"category": ("Gas",)}}),
])
def test_follow_up_changes_only_what_it_says(question, change):
    found = follow_up(question, GROCERIES, NAMES, METRICS, [SAVED], TODAY)
    assert vars(found) == vars(GROCERIES) | change


def test_ask_how_an_answer_was_calculated_and_for_its_records():
    saved = Request("saved", TOTAL, (Y2024,))
    assert follow_up("how is that calculated?", saved, NAMES, METRICS, [SAVED], TODAY) \
        == CardRequest(SAVED, (Y2024,))
    explained = follow_up("explain that", GROCERIES, NAMES, METRICS, [SAVED], TODAY)
    assert explained.card.id == "metric category_spending"
    assert dict(explained.filters) == GROCERIES.filters
    records = follow_up("show me the records", GROCERIES, NAMES, METRICS, [SAVED], TODAY)
    assert records == RecordRequest((EXPENSE,), names=(("category", ("Grocery",)),), period=Y2025)


def test_a_new_question_is_not_a_follow_up():
    for question in ("How much did I earn in 2024?", "What does P/E mean?", "Which trip cost most?"):
        assert follow_up(question, GROCERIES, NAMES, METRICS, [SAVED], TODAY) is None


def test_what_about_keeps_the_period():
    income = Request("earning", TOTAL, (ALL_YEARS,))
    assert keep_period(income, "what about my income?", GROCERIES, TODAY).periods == (Y2025,)
    assert keep_period(income, "How much did I earn?", GROCERIES, TODAY) == income


def test_stock_follow_up_explains_the_rule():
    signals = Card("buy_signals", "Rule", ("How?",), "...", "MONEY_RULES.md")
    found = follow_up("why?", StockRequest("signal", ("AAA",)), NAMES, METRICS, [signals], TODAY)
    assert found.card is signals




@pytest.mark.parametrize("question", [
    "give me the expense id 456", "expense ID: 456", "expense_id 456", "what is expense id 456?", "expense #456",
    "give me the id 456 expense", "the expense whose id is 456", "show me expense number 456"])
def test_an_id_is_read_however_it_is_said(question):
    found = route(question, tools(), TODAY)
    assert (found.kinds, found.id, found.more_ids) == ((EXPENSE,), 456, ())


def test_several_ids():
    for question in ("give me the expense id 456 or expense id 123", "expense ids 456, 123", "expense 456 and 123"):
        found = read_ids(question)
        assert (found.kinds, found.id, found.more_ids) == ((EXPENSE,), 456, (123,))
    mixed = read_ids("transaction id 7 and expense id 8")
    assert (mixed.kinds, mixed.id, mixed.others) == ((TRANSACTION,), 7, ("Show expense ID 8",))
    assert read_ids("id 456").kinds == (EXPENSE, INCOME, TRANSACTION)


@pytest.mark.parametrize("question", [
    "give me the id of my expenses in 2025", "expense ids for 2025", "expenses 2025", "expenses over 500 dollars",
    "my 5 biggest expenses", "how do I change expense 456?", "expense of $45.20", "the id for the 45.20 expense",
    "delete expense 456", "give me the expense id"])
def test_other_numbers_are_not_ids(question):
    assert read_ids(question) is None


def test_the_next_id_is_in_the_same_list():
    before = RecordRequest((INCOME,), id=5)
    assert route("what about id 6", tools(), TODAY, before) == RecordRequest((INCOME,), id=6)
    assert route("and 7?", tools(), TODAY, before) == RecordRequest((INCOME,), id=7)


def test_answers_by_id():
    def read(sql, params=None):
        rows = _rows("2025-02-01").assign(id=params[0], source="Work", payer="", notes="", fund_category="")
        return rows if (" FROM expense e" in sql) == (params[0] < 100) else rows.head(0)

    both = answer_records(RecordRequest((EXPENSE,), id=1, more_ids=(2, 300)), read)
    assert both.about == "ID 1, 2" and len(both.table) == 2 and "IN (1, 2)" in both.sql[0]
    assert "no expense with ID 300, but there is an income" in both.lines[0]
    assert "Ask for “income ID 300”" in answer_records(RecordRequest((EXPENSE,), id=300), read)


def test_how_is_that_calculated_after_a_public_rate():
    rate = MarketRequest("interest rate")
    assert route("how is that calculated?", tools(), TODAY, rate) == rate


def test_records_behind_an_explanation():
    given = tools()
    card = knowledge.metric_card(given.metrics["category_spending"])
    before = CardRequest(card, (Y2024,), (("category", ("Gas",)),))
    found = route("show me the records", given, TODAY, before)
    assert (found.kinds, found.names, found.period) == ((EXPENSE,), (("category", ("Gas",)),), Y2024)
