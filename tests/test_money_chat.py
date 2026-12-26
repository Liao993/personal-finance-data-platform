"""AI Chat without the model or a database: reading the question, what the model
may choose from, and the answer's numbers."""
import datetime as dt
import re
from decimal import Decimal
from pathlib import Path

import pandas as pd
import pytest
import yaml
from modules.money_chat import answer as chat_answer
from modules.money_chat.conversation import follow_up
from modules.money_chat.local_model import (
    AVERAGE,
    NONE,
    TOTAL,
    Choice,
    MetricPicker,
    load_examples,
    shows,
)
from modules.money_chat.question import (
    ALL_YEARS,
    Names,
    read_names,
    read_periods,
    read_show,
    year_period,
)
from modules.money_chat.semantic import Metric
from modules.money_chat.understand import Request, allowed_choices, understand
from utils import local_model

ROOT = Path(__file__).resolve().parents[1]
CHAT = ROOT / "app" / "modules" / "money_chat"
TODAY = dt.date(2026, 12, 22)
NAMES = Names(
    categories={"Grocery": "grocery", "Food Outside": "food_outside", "Gas": "gas",
                "Car": "car", "Clothing": None, "Others": None},
    funds={"Trip Fund": "short_term", "Medium-term Saving": "medium_term"},
    sources=("Salary",), payers=("Company A",),
    trips=("Vancouver-072024", "Vancouver-052025"), travel_categories=("Hotel",),
    accounts=("Main Chequing",),
)


def make_metric(name, dims=(), **values):
    defaults = dict(
        label=name, description="", ask=name, group="Spending", page="Home", details=(),
        format="money", sum_of=None, words=(), share_of_earning=None, leave_out=(),
        dimensions={d: d for d in (*dims, "month", "year")})
    return Metric(name=name, **(defaults | values))


METRICS = {m.name: m for m in (
    make_metric("spending"),
    make_metric("category_spending", dims=("category",)),
    make_metric("trip_cost", dims=("trip",), words=("trip",)),
    make_metric("months_with_data", ask=None, format="count"),
)}


@pytest.mark.parametrize("question, start, end", [
    ("groceries in 2025", "2025-01-01", "2025-12-31"),
    ("groceries last year", "2025-01-01", "2025-12-31"),
    ("groceries in March 2025", "2025-03-01", "2025-03-31"),
    ("groceries in Q2 2025", "2025-04-01", "2025-06-30"),
    ("spending last month", "2026-11-01", "2026-11-30"),
    ("spending in the last 3 months", "2026-09-01", "2026-11-30"),
    ("spending since 2024", "2024-01-01", "2026-12-31"),
    ("spending from 2023 to 2025", "2023-01-01", "2025-12-31"),
])
def test_reads_one_period(question, start, end):
    (period,) = read_periods(question, TODAY)
    assert (period.start.isoformat(), period.end.isoformat()) == (start, end)


def test_compared_years_stay_two_periods():
    assert read_periods("Compare 2025 and 2024", TODAY) == [year_period(2024), year_period(2025)]
    assert read_periods("spending of all years", TODAY) == [ALL_YEARS]
    assert read_periods("how much may I spend", TODAY) == []  # not the month


@pytest.mark.parametrize("question, expected", [
    ("how much for groceries", {"category": ("Grocery",)}),
    ("cost of my car", {"category": ("Car", "Gas")}),
    ("eating out in 2025", {"category": ("Food Outside",)}),
    ("medium-term fund withdrawals", {"fund": ("Medium-term Saving",)}),
    ("the Vancouver trip in 2025", {"trip": ("Vancouver-052025",)}),
    ("salary from Company A", {"source": ("Salary",), "payer": ("Company A",)}),
    ("how much did others cost", {}),
])
def test_reads_names(question, expected):
    assert read_names(question, NAMES) == expected


@pytest.mark.parametrize("question, show", [
    ("How much did I spend?", "total"), ("spending by month", "month"),
    ("groceries per month", "average"), ("saving rate each year", "year"),
    ("which category cost the most", "category"), ("spending in 2025", None),
])
def test_reads_how_to_show(question, show):
    assert read_show(question) == show


def test_model_only_gets_choices_that_know_the_name():
    choices = allowed_choices("groceries", METRICS, {"category": ("Grocery",)}, None)
    assert {c.metric for c in choices} == {NONE, "category_spending"}
    choices = allowed_choices("what did each trip cost", METRICS, {}, "trip")
    assert choices == [Choice(NONE, TOTAL), Choice("trip_cost", "trip")]


def test_follow_up_keeps_the_number_without_the_model():
    before = Request("category_spending", TOTAL, (year_period(2025),), {"category": ("Grocery",)})
    after = follow_up("and in 2024?", before, NAMES, METRICS, [], TODAY)
    assert after == Request("category_spending", TOTAL, (year_period(2024),),
                            {"category": ("Grocery",)})
    assert follow_up("How much did I earn?", before, NAMES, METRICS, [], TODAY) is None


def test_question_the_app_cannot_answer():
    assert understand("the weather", METRICS, NAMES, lambda q, c: c[0], TODAY) is None


class FakeLayer:
    """Returns the query itself as "SQL"; fake_read answers it."""

    metrics = METRICS

    def sql(self, query):
        return query


def fake_read(query):
    year = Decimal(query.start.year - 2000) if query.start else Decimal(1)
    amounts = {"months_with_data": 4}
    if query.group_by:
        return pd.DataFrame({query.group_by: ["a", None, "b"],
                             query.metrics[0]: [Decimal(1), Decimal(5), Decimal(0)]})
    return pd.DataFrame([{m: amounts.get(m, year * 100) for m in query.metrics}])


def test_comparison_gives_the_change():
    result = chat_answer.answer(
        Request("spending", TOTAL, (year_period(2024), year_period(2025))), FakeLayer(), fake_read)
    assert result.values == [("2024", "$2,400.00"), ("2025", "$2,500.00")]
    assert result.change == "+$100.00 (+4.17%)"


def test_average_divides_by_months_with_data():
    result = chat_answer.answer(
        Request("spending", AVERAGE, (year_period(2024),)), FakeLayer(), fake_read)
    assert result.values == [("2024", "$600.00")]


def test_list_is_biggest_first_and_drops_empty_groups():
    result = chat_answer.answer(Request("category_spending", "category"), FakeLayer(), fake_read)
    assert result.table.values.tolist() == [["(none)", 5.0], ["a", 1.0]]


# --- the files you edit -------------------------------------------------------

def _yaml_metrics() -> dict[str, dict]:
    path = ROOT / "dbt/budget_project/models/semantic/semantic_layer.yml"
    return {m["name"]: m for m in yaml.safe_load(path.read_text())["metrics"]}


def _meta(metric: dict) -> dict:
    return (metric.get("config") or {}).get("meta") or {}


def _test_questions() -> list[dict]:
    sets = yaml.safe_load((CHAT / "test_questions.yml").read_text())
    return [q for group in sets for q in group["questions"]]


def test_every_metric_you_can_ask_for_says_where_to_check_it():
    for name, metric in _yaml_metrics().items():
        meta = _meta(metric)
        if meta.get("ask"):
            assert meta.get("group") and meta.get("page") and metric.get("description"), name
        for other in (*meta.get("details", ()), meta.get("share_of_earning")):
            assert other is None or other in _yaml_metrics(), (name, other)


def test_questions_use_known_metrics_and_the_exam_is_not_in_the_examples():
    known = {n for n, m in _yaml_metrics().items() if _meta(m).get("ask")} | {NONE}
    examples = load_examples()
    exam = _test_questions()
    assert {c.metric for _, c in examples} | {q["metric"] for q in exam} <= known

    def plain(text):
        return " ".join(re.findall(r"\w+", text.lower()))

    assert not {plain(ask) for ask, _ in examples} & {plain(q["ask"]) for q in exam}


def test_average_only_for_money_with_a_period():
    assert AVERAGE in shows(METRICS["spending"])
    assert AVERAGE not in shows(make_metric("rate", format="percent"))


class FakeModel:
    """One token per letter; it prefers the letters of `answer`."""

    def __init__(self, answer=""):
        self.answer, self.said, self.prompts, self.closed = answer, "", 0, False

    def close(self):
        self.closed = True

    def tokens(self, text, marks=True):
        return [ord(letter) for letter in text]

    def read_prompt(self, tokens, file):
        self.prompts += 1
        self.length = len(tokens)

    def read(self, tokens, after=0):
        if after == self.length:
            self.said = ""
        self.said += "".join(map(chr, tokens))

    def best(self, options):
        wanted = self.answer[len(self.said.split("</think>\n\n")[-1]):][:1]
        return ord(wanted) if wanted and ord(wanted) in options else options[0]


def test_only_one_local_model_stays_in_memory(monkeypatch):
    monkeypatch.setattr(local_model, "_loaded", {})
    monkeypatch.setattr(local_model, "_read", lambda folder, context: FakeModel())
    with local_model.use(Path("a"), 10) as first:
        pass
    with local_model.use(Path("a"), 10) as again:
        assert again is first and not first.closed
    with local_model.use(Path("b"), 10):
        assert first.closed
    assert list(local_model._loaded) == [Path("b")]


@pytest.mark.parametrize("wanted", ["spending | total", "spending | month", "none"])
def test_the_model_can_only_choose_from_the_list(monkeypatch, wanted):
    monkeypatch.setattr(local_model, "_loaded", {})
    monkeypatch.setattr(local_model, "_read", lambda folder, context: FakeModel(wanted))
    choices = [Choice("spending", "total"), Choice("spending", "month"), Choice("none", "total")]
    chosen = MetricPicker({"spending": METRICS["spending"]}).pick("What did I spend?", choices)
    assert (chosen.metric if chosen.metric == "none" else f"{chosen.metric} | {chosen.show}") == wanted
