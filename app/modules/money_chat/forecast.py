"""Estimates for the next year, and what changed most.

Simple on purpose: a year of one household is too little data for a real model.
Two rules are tried on the past (the last 12 full months again, or half of last
year's change on top) and the one that was least wrong is used; the answer says
how wrong it was. Nothing here is a plan or advice, and every answer says so.
"""
from __future__ import annotations

import datetime as dt
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal

import pandas as pd  # type: ignore
from modules.money_chat.answer import Answer, Reader
from modules.money_chat.question import ALL_YEARS, Names, Period, read_names
from modules.money_chat.semantic import Metric, SemanticLayer
from modules.money_chat.understand import Request, understand
from utils.formatting import money
from utils.marts import read_mart

YEAR = 12
CARD = "estimate"
PAGE = "Historical Stats (the months it is based on)"
OVERVIEW = ("monthly_earning", "housing_spending", "non_housing_spending", "retirement_saving")
MOST_CHANGES = 5

_FUTURE = (r"\b(next|coming|following|future) (12 months|years?)\b|\bin the future\b|\bforecast\w*|\bpredict\w*"
           r"|\bprojec(t|ted|tions?)\b|\bestimat(e|ed|es|ion)\b|\bexpect(ed)?\b")
_WILL = r"\b(will|going to|gonna)\b"
_CHANGES = (r"\bwhat (has )?(changed|went up|grew|rose|increased)( the)? most\b"
            r"|\b(how|where) (can|could|do|should|might) i (save (more|money)|spend less|cut( back)?)\b"
            r"|\b(suggest(ions?)?|tips?|ideas?)\b.*\b(sav(e|ing)|spend(ing)?|money|budget|next year)\b")
_EXPLAINS = r"\b(calculat\w*|mean(s|ing)?|work(s|ed)?( out)?|made|counted|reliable)\b"
# Things a year of your own months says nothing about.
_NOT_MINE = (r"\b(tax(es)?|stocks?|etfs?|shares?|markets?|portfolio|prices?|rates?|inflation|eps|p ?/ ?e|room"
             r"|limits?|weather|retire)\b")
_A_NUMBER = r"\b(earn\w*|income|salary|make|spen[dt]\w*|spending|costs?|sav(e|ing|ings|ed)|put|housing|deposit\w*)\b"


@dataclass(frozen=True)
class ForecastRequest:
    """metric None = the overview; changes = what changed most."""

    metric: str | None = None
    filters: dict[str, tuple[str, ...]] = field(default_factory=dict)
    year: int = 0
    changes: bool = False


def read_forecast_question(question: str, metrics: dict[str, Metric], names: Names,
                           pick: Callable, today: dt.date) -> ForecastRequest | None:
    text = question.lower().strip()
    if re.search(_EXPLAINS, text) or re.search(_NOT_MINE, text):
        return None
    if re.search(_CHANGES, text):
        return ForecastRequest(changes=True, year=today.year)
    years = [int(y) for y in re.findall(r"\b20\d\d\b", text) if int(y) > today.year]
    if not (years or re.search(_FUTURE, text) or re.search(_WILL, text) and re.search(_A_NUMBER, text)):
        return None
    year = min(years) if years else today.year + 1
    # The rest of the question names the number, as if it asked about the past.
    rest = re.sub(rf"{_FUTURE}|{_WILL}|\b20\d\d\b|\b(for|in|the|what|about|give|me|a|an|my|of|is|are)\b", " ", text)
    if not re.search(_A_NUMBER, rest) and not read_names(question, names):
        return ForecastRequest(year=year)
    past = re.sub(rf"{_FUTURE}|\b20\d\d\b", " ", re.sub(_WILL, "did", text))
    found = understand(" ".join(past.split()), metrics, names, pick, today)
    category = read_names(question, names).get("category")
    if category and (found is None or "category" not in found.filters):
        return ForecastRequest("category_spending", {"category": category}, year)
    if not isinstance(found, Request) or not _can_estimate(metrics[found.metric]):
        return ForecastRequest(year=year)
    return ForecastRequest(found.metric, found.filters, year)



def _can_estimate(metric: Metric) -> bool:
    return metric.has_period and metric.format == "money" and not metric.sum_of


# --- the arithmetic -----------------------------------------------------------

@dataclass(frozen=True)
class Estimate:
    last: Decimal                 # the last 12 full months
    value: Decimal                # the estimate
    with_trend: bool = False
    error: float | None = None    # average miss on the past, 0.12 = 12%
    checks: int = 0


def _same(before: list[Decimal]) -> Decimal:
    return sum(before[-YEAR:], Decimal(0))


def _trend(before: list[Decimal]) -> Decimal:
    last, earlier = _same(before), _same(before[:-YEAR])
    return max(Decimal(0), last + (last - earlier) / 2)


def _misses(rule, months: list[Decimal], first: int) -> list[float]:
    """How wrong the rule was each time, standing at an earlier month."""
    found = []
    for at in range(first, len(months) - YEAR + 1):
        real = sum(months[at:at + YEAR], Decimal(0))
        if real:
            found.append(abs(float((rule(months[:at]) - real) / real)))
    return found


def estimate(months: list[Decimal]) -> Estimate:
    """``months`` = one amount per full month, oldest first, at least 12."""
    last, rule, first = _same(months), _same, YEAR
    trend = _misses(_trend, months, 2 * YEAR)
    same = _misses(_same, months, 2 * YEAR)
    if len(trend) >= 3 and sum(trend) < sum(same):
        rule, first = _trend, 2 * YEAR
    misses = _misses(rule, months, first)
    return Estimate(last, rule(months), rule is _trend,
                    sum(misses) / len(misses) if misses else None, len(misses))


# --- the answers --------------------------------------------------------------

def _month(value) -> str:
    return pd.Timestamp(value).strftime("%Y-%m")


def _by_month(reader: Reader, metrics: list[str], filters: dict) -> dict[str, dict[str, Decimal]]:
    """{metric: {month: amount}}"""
    df = reader.frame(metrics, filters, ALL_YEARS, "month")
    return {m: {_month(g): Decimal(str(v or 0)) for g, v in zip(df["group"], df[m])} for m in metrics}


def _full_months(reader: Reader, today: dt.date) -> list[str]:
    """Months before this one with both earning and spending, oldest first."""
    found = _by_month(reader, ["monthly_earning", "regular_spending"], {})
    this_month = f"{today:%Y-%m}"
    return sorted(m for m, v in found["monthly_earning"].items()
                  if m < this_month and v > 0 and found["regular_spending"].get(m, 0) > 0)


def _about(months: list[str]) -> str:
    first, last = (f"{pd.Timestamp(m + '-01'):%b %Y}" for m in (months[-YEAR], months[-1]))
    return f"based on your last 12 full months, {first} to {last}"


def _reliable(found: Estimate) -> str:
    if found.error is None:
        return "There is not enough history yet to check how good this estimate is"
    times = "once" if found.checks == 1 else f"{found.checks} times"
    return f"Tried {times} on your own past, this method was {found.error * 100:.0f}% off on average"


def answer_forecast(request: ForecastRequest, layer: SemanticLayer, today: dt.date,
                    read=read_mart) -> Answer | str:
    reader = Reader(layer, read)
    months = _full_months(reader, today)
    if len(months) < YEAR:
        return (f"An estimate needs 12 full months with earning and spending; you have {len(months)} so far.")
    if request.changes:
        return _changes(reader, months)
    names = list(OVERVIEW) if request.metric is None else [request.metric]
    amounts = _by_month(reader, names, request.filters)
    found = {name: estimate([amounts[name].get(m, Decimal(0)) for m in months]) for name in names}
    lines = []
    if request.metric is None:
        earning, spending = found["monthly_earning"], ("housing_spending", "non_housing_spending")
        kept = earning.value - sum(found[n].value for n in spending)
        value = f"{money(kept)} left after spending"
        lines.append("This is earning minus housing and non-housing spending. Retirement saving comes out of what is left")
        lines.append(_reliable(earning) + " for earning")
    else:
        one = found[request.metric]
        value = money(one.value)
        lines.append(f"Per month, about: {money(one.value / YEAR)}")
        if one.error is not None:
            low, high = (one.value * Decimal(str(1 + s * one.error)) for s in (-1, 1))
            lines.append(f"Likely between: {money(max(low, Decimal(0)))} and {money(high)}")
        lines.append(_reliable(one))
        lines.append("Half of last year's change is added" if one.with_trend else
                     "It assumes the next year looks like the last 12 months")
    lines.append("This is an estimate, not a plan. A new job, a move or a big trip changes it")
    if request.year > today.year + 1:
        lines.append(f"{request.year} is further away than one year, so it is less sure")
    table = pd.DataFrame({
        "Amount": [layer.metrics[n].label for n in names],
        "Last 12 full months": [money(found[n].last) for n in names],
        f"Estimate {request.year}": [money(found[n].value) for n in names],
        "Off on average": ["not known" if found[n].error is None else f"{found[n].error * 100:.0f}%"
                           for n in names]})
    label = layer.metrics[request.metric].label if request.metric else ""
    said = [v for values in request.filters.values() for v in values]
    return Answer(title=f"Estimate {request.year}" + (f": {label[0].lower()}{label[1:]}" if label else ""),
                  about=" · ".join([*said, _about(months)]), values=[("", value)], lines=lines, table=table,
                  text_table=True, page=PAGE, sql=reader.sql,
                  meaning="Two simple rules are tried on your past months and the one that was least wrong "
                          "is used. No AI writes this number.")


def _by_category(reader: Reader, months: list[str]) -> dict[str, Decimal]:
    first = pd.Timestamp(f"{months[0]}-01").date()
    last = (pd.Timestamp(f"{months[-1]}-01") + pd.offsets.MonthEnd(0)).date()
    df = reader.frame(["category_spending"], {}, Period(f"{months[0]} to {months[-1]}", first, last), "category")
    return {str(g): Decimal(str(v or 0)) for g, v in zip(df["group"], df["category_spending"])}


def _changes(reader: Reader, months: list[str]) -> Answer | str:
    """Spending per category: the last 12 full months and the 12 before."""
    if len(months) < 2 * YEAR:
        return f"Comparing two years needs 24 full months; you have {len(months)} so far."
    before, now = (_by_category(reader, part) for part in (months[-2 * YEAR:-YEAR], months[-YEAR:]))
    rows = sorted(((name, before.get(name, Decimal(0)), now.get(name, Decimal(0)))
                   for name in {*before, *now}), key=lambda r: r[1] - r[2])
    up = [r for r in rows if r[2] > r[1]][:MOST_CHANGES]
    if not up:
        return "No spending category went up in the last 12 full months."
    top = up[:3]
    saved = sum(r[2] - r[1] for r in top)
    return Answer(
        title="What went up most", about=_about(months) + " against the 12 before",
        values=[("", f"{top[0][0]}: +{money(top[0][2] - top[0][1])}")],
        lines=[f"If {', '.join(r[0] for r in top)} went back to the year before, you would keep "
               f"{money(saved)} more a year",
               "A rise can be a choice or a one-time cost, so look at the records first"],
        table=pd.DataFrame({"Category": [r[0] for r in up], "12 months before": [money(r[1]) for r in up],
                            "Last 12 months": [money(r[2]) for r in up],
                            "Change": [f"+{money(r[2] - r[1])}" for r in up]}),
        text_table=True, page="Historical Stats, category cards", sql=reader.sql[:2],
        meaning="Spending per category, whoever paid (earning or a fund), housing left out.")
