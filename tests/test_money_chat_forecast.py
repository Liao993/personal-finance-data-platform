"""AI Chat estimates: which questions are about the future, and the arithmetic."""
import datetime as dt
from decimal import Decimal
from pathlib import Path

import pandas as pd
import pytest
import yaml
from modules.money_chat.forecast import (
    ForecastRequest,
    answer_forecast,
    estimate,
    read_forecast_question,
)
from modules.money_chat.local_model import Choice
from modules.money_chat.question import Names
from modules.money_chat.semantic import Metric

CHAT = Path(__file__).resolve().parents[1] / "app" / "modules" / "money_chat"
TODAY = dt.date(2026, 12, 26)
NAMES = Names(categories={"Grocery": "grocery"})


def _metric(name, dims=()):
    return Metric(name=name, label=name.replace("_", " ").capitalize(), description=name, ask=name, group="",
                  page=None, details=(), format="money", sum_of=None, words=(), share_of_earning=None,
                  dimensions={d: d for d in (*dims, "month", "year")}, leave_out=())


METRICS = {m.name: m for m in (
    _metric("monthly_earning"), _metric("regular_spending"), _metric("housing_spending"),
    _metric("non_housing_spending"), _metric("retirement_saving"), _metric("category_spending", ("category",)))}


def _pick(text, choices):
    wanted = "category_spending" if "groc" in text else "monthly_earning"
    return next(c for c in choices if isinstance(c, Choice) and c.metric == wanted)


def _read(question):
    return read_forecast_question(question, METRICS, NAMES, _pick, TODAY)


@pytest.mark.parametrize("question, wanted", [
    ("What will next year look like?", ForecastRequest(year=2027)),
    ("forecast 2028", ForecastRequest(year=2028)),
    ("How much will I earn next year?", ForecastRequest("monthly_earning", {}, 2027)),
    ("groceries in 2027", ForecastRequest("category_spending", {"category": ("Grocery",)}, 2027)),
    ("What went up most?", ForecastRequest(changes=True, year=2026)),
    ("How can I save more?", ForecastRequest(changes=True, year=2026)),
])
def test_reads_questions_about_the_future(question, wanted):
    assert _read(question) == wanted


@pytest.mark.parametrize("question", [
    "How much did I earn in 2025?", "How much tax will I owe next year?", "Will the stock market go up?",
    "How is the estimate for next year calculated?", "When will my TFSA room come back?",
])
def test_leaves_other_questions_alone(question):
    assert _read(question) is None


def test_no_question_for_a_number_or_a_card_is_taken():
    for file in ("test_questions.yml", "knowledge_questions.yml"):
        asked = [q["ask"] for s in yaml.safe_load((CHAT / file).read_text()) for q in s["questions"]]
        assert [q for q in asked if _read(q)] == []


def test_estimate_repeats_the_last_12_months_and_knows_its_error():
    flat = estimate([Decimal(100)] * 24)
    assert (flat.last, flat.value, flat.error, flat.checks) == (1200, 1200, 0.0, 1)
    assert estimate([Decimal(100)] * 12).error is None  # nothing to check it on yet
    # 100 a month, then 200 a month: "the same again" was half of what really came.
    assert estimate([Decimal(100)] * 12 + [Decimal(200)] * 12).error == pytest.approx(0.5)


def test_estimate_uses_the_trend_only_when_it_was_less_wrong():
    rising = estimate([Decimal(100 + i) for i in range(40)])
    assert rising.with_trend and rising.value > rising.last
    up_and_down = estimate([Decimal(100 + 50 * ((i // 12) % 2)) for i in range(48)])
    assert not up_and_down.with_trend and up_and_down.value == up_and_down.last


class FakeLayer:
    metrics = METRICS

    def sql(self, query):
        return query


def _months(count):
    return [dt.date(2024 + i // 12, i % 12 + 1, 1) for i in range(count)]


def _reader(count):
    def read(query):
        if query.group_by == "category":
            grocery = 900 if query.start.year == 2025 else 600
            return pd.DataFrame({"category": ["Grocery", "Gas"], "category_spending": [grocery, 100]})
        rows = {"month": _months(count) + [dt.date(2026, 12, 1)]}  # December has only just begun
        return pd.DataFrame(rows | {m: [Decimal(300 if m == "monthly_earning" else 100)] * count + [Decimal(5)]
                                    for m in query.metrics})
    return read


def test_overview_adds_up_and_is_called_an_estimate():
    result = answer_forecast(ForecastRequest(year=2027), FakeLayer(), TODAY, _reader(24))
    assert result.values == [("", "$1,200.00 left after spending")]  # 3600 - 1200 - 1200
    assert result.title.startswith("Estimate 2027") and "Jan 2025 to Dec 2025" in result.about
    assert any("an estimate, not a plan" in line for line in result.lines)


def test_too_little_history_gives_no_number():
    assert "you have 8 so far" in answer_forecast(ForecastRequest(year=2027), FakeLayer(), TODAY, _reader(8))
    assert "24 full months" in answer_forecast(ForecastRequest(changes=True), FakeLayer(), TODAY, _reader(20))


def test_what_went_up_most():
    result = answer_forecast(ForecastRequest(changes=True), FakeLayer(), TODAY, _reader(24))
    assert result.values == [("", "Grocery: +$300.00")]
    assert result.table["Category"].tolist() == ["Grocery"]
