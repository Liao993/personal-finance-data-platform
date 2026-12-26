"""Follow-up questions: what a question means after the ones before it.

Each answer keeps its request (the number, names, period, how it is shown). A
follow-up changes only what it says and keeps the rest, so a conversation can go
on for as long as you like:

    How much did I spend on groceries in 2025?   groceries, 2025
    and in 2024?                                 groceries, 2024
    by month                                     groceries, 2024, per month
    show me the records                          the grocery expenses of 2024
    what about gas?                              gas, 2024

Rules read this, not the model, so it takes no time and is easy to test.
"""
from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field, replace

from modules.money_chat import forecast, portfolio
from modules.money_chat.forecast import ForecastRequest
from modules.money_chat.knowledge import Card, card_for, fits
from modules.money_chat.local_model import AVERAGE, TOTAL, shows
from modules.money_chat.market import MarketRequest
from modules.money_chat.portfolio import PortfolioRequest
from modules.money_chat.question import (
    ALL_YEARS,
    CATEGORY_WORDS,
    MONTHS,
    Names,
    Period,
    read_names,
    read_periods,
    read_show,
    year_period,
)
from modules.money_chat.records import (
    EXPENSE,
    INCOME,
    TRANSACTION,
    RecordRequest,
    read_place,
)
from modules.money_chat.semantic import Metric
from modules.money_chat.stocks import EPS, PE, StockRequest
from modules.money_chat.understand import Request

_ABOUT_IT = r"(that|this|it|these|those|the (number|amount|total|answer|result))"
_EXPLAIN_IT = re.compile(
    rf"\bhow\b.*\b{_ABOUT_IT}\b.*\b(calculat\w*|work\w*|comput\w*|made|come|get|add\w*|count\w*)\b"
    rf"|\bhow\b.*\b(calculat\w*|work\w* out|comput\w*|get|add up)\b.*\b{_ABOUT_IT}\b"
    rf"|\b(explain|why)\b( is| was)?( {_ABOUT_IT})?( to me| so (high|low|much|big))?\W*$"
    rf"|\bwhat does {_ABOUT_IT} mean\b"
    r"|\b(show|see|give)\b.*\b(calculation|formula|steps|working)\b")
_RECORDS = re.compile(
    r"^(and |so |ok |please )*(can you |could you |i want to )?(show|list|see|give|find|which|what( are| were)?)\b.*"
    r"\b(records?|expenses|transactions|purchases|rows|ones|ids?|details|all of (them|it))\W*$")
_COMPARE = re.compile(r"\b(compare[ds]?|vs|versus|against|than|difference)\b")
_YEAR_BEFORE = re.compile(r"\bthe (year before|previous year|prior year)\b|\ba year (earlier|before)\b")
_YEAR_AFTER = re.compile(r"\bthe (year after|next year|following year)\b|\ba year later\b")
# Words that add no new subject: when nothing else is left, it is a follow-up.
_FILL = set("""a about again against all also an and are as at average avg back be before between break
breakdown but by can categories category chart compare compared could did difference do does down each
earlier every following for from fund funds get give go how i in instead is it just later let list look
make may me mean month monthly months more much my next no now number numbers of ok okay on one only or
over overall per percent please previous prior result same see show since so source sources split sum
table than that the their them then there these this those to total totals trend trip trips until up us
usually where come comes versus vs want was were what whats when with would year yearly years yes you after late last past
current far ytd date time ever typical account accounts payer payers""".split())
# Which single records are behind a number.
_KIND = {"Spending": EXPENSE, "Travel": EXPENSE, "Money in": INCOME, "Funds": TRANSACTION,
         "Saving": TRANSACTION}
_STOCK_CARDS = {EPS: "eps", PE: "pe_ratio"}


@dataclass(frozen=True)
class CardRequest:
    """An explanation, with the periods and names of its worked example."""

    card: Card
    periods: tuple[Period, ...]
    filters: tuple[tuple[str, tuple[str, ...]], ...] = ()
    others: tuple[str, ...] = field(default=(), compare=False)  # almost as close


def _new_subject(question: str, names: Names) -> list[str]:
    """The words that are not a time, a way to show, a known name or filler."""
    text = question.lower()
    known = {part for values in read_names(question, names).values() for v in values
             for part in re.findall(r"[^\W_]+", v.lower())}
    for pattern in CATEGORY_WORDS:
        text = re.sub(rf"\b({pattern})\b", " ", text)
    return [w for w in re.findall(r"[^\W_]+", text.replace("'s", ""))
            if w not in _FILL and w not in MONTHS and w not in known
            and w.rstrip("s") not in {k.rstrip("s") for k in known}
            and not re.fullmatch(r"\d+|q[1-4]", w)]


def _moved(period: Period, years: int) -> Period | None:
    if period.start is None or period.end is None:
        return None
    if (period.start.month, period.end.month) == (1, 12) and period.start.year == period.end.year:
        return year_period(period.start.year + years)
    try:
        start = period.start.replace(year=period.start.year + years)
        after = period.end + dt.timedelta(days=1)
        end = after.replace(year=after.year + years) - dt.timedelta(days=1)
    except ValueError:  # 29 February
        return None
    label = re.sub(r"\b20\d\d\b", lambda m: str(int(m[0]) + years), period.label)
    return Period(label, start, end)


def read_new_periods(question: str, before: tuple[Period, ...], today: dt.date) -> tuple[Period, ...]:
    """The periods the follow-up names; "compare with 2024" adds to the ones before."""
    text = question.lower()
    shift = -1 if _YEAR_BEFORE.search(text) else 1 if _YEAR_AFTER.search(text) else 0
    if shift:
        moved = _moved(before[0], shift) if before else None
        found = (moved,) if moved else ()
    else:
        found = tuple(read_periods(question, today))
    if len(found) == 1 and _COMPARE.search(text) and before and before != (ALL_YEARS,) \
            and found[0] not in before:
        return tuple(sorted({before[-1], found[0]}, key=lambda p: (p.start or dt.date.min,
                                                                   p.end or dt.date.max)))
    return found


def periods_of(request) -> tuple[Period, ...]:
    if isinstance(request, RecordRequest):
        return (request.period,)
    return getattr(request, "periods", ())


def _explain(before, cards: list[Card], metrics: dict[str, Metric]) -> CardRequest | MarketRequest | None:
    if isinstance(before, Request):
        card = card_for(metrics[before.metric], before.filters, cards, metrics)
        filters = before.filters if fits(card, before.filters, metrics) else {}
        return CardRequest(card, before.periods, tuple(filters.items()))
    if isinstance(before, StockRequest):
        wanted = _STOCK_CARDS.get(before.topic, "buy_signals")
        return next((CardRequest(c, (ALL_YEARS,)) for c in cards if c.id == wanted), None)
    if isinstance(before, PortfolioRequest):
        return next((CardRequest(c, (ALL_YEARS,)) for c in cards if c.id == portfolio.CARDS[before.topic]), None)
    if isinstance(before, ForecastRequest):
        return next((CardRequest(c, (ALL_YEARS,)) for c in cards if c.id == forecast.CARD), None)
    # A public rate: the same answer again says what was compared, and its source.
    return before if isinstance(before, (CardRequest, MarketRequest)) else None


def _records(before, metrics: dict[str, Metric]) -> RecordRequest | None:
    if isinstance(before, RecordRequest):
        return replace(before, only=None, each=None) if before.id is None else None
    if isinstance(before, CardRequest) and before.card.result in metrics:  # the number it explains
        before = Request(before.card.result, periods=before.periods, filters=dict(before.filters))
    if isinstance(before, Request) and metrics[before.metric].has_period:
        kind = _KIND.get(metrics[before.metric].group)
        if kind:
            first, last = before.periods[0], before.periods[-1]
            period = first if first == last else Period(f"{first.label} to {last.label}",
                                                        first.start, last.end)
            return RecordRequest((kind,), names=tuple(before.filters.items()), period=period)
    return None


def follow_up(question: str, before, names: Names, metrics: dict[str, Metric], cards: list[Card],
              today: dt.date):
    """The request a follow-up means, or None when the question stands on its own."""
    if before is None:
        return None
    text = question.lower().strip()
    next_id = re.fullmatch(r"(?:(?:and|or|what about|how about|now|ok|then)\b\s*)*(?:number |no\.? )?(\d{1,9})\W*", text)
    if next_id and isinstance(before, RecordRequest) and before.id is not None:
        return replace(before, id=int(next_id[1]), more_ids=(), others=())
    if len(text.split()) <= 14 and _EXPLAIN_IT.search(text):
        return _explain(before, cards, metrics)
    if _RECORDS.search(text) and not _new_subject(re.sub(
            r"\b(records?|expenses|transactions|purchases|rows|ones|ids?|details)\b", " ", text), names):
        return _records(before, metrics)

    if isinstance(before, ForecastRequest):
        names_said = read_names(question, names)
        if before.metric and names_said and not _new_subject(question, names) \
                and set(names_said) <= set(metrics[before.metric].ask_by):
            return replace(before, filters=before.filters | names_said)
        return None
    if isinstance(before, PortfolioRequest):
        return portfolio.follow_up_portfolio(question, before, names)

    periods = read_new_periods(question, periods_of(before), today)
    show, filters = read_show(question), read_names(question, names)
    if show == "year" and not periods and all(p.start and p.start.year == p.end.year
                                              for p in periods_of(before)):
        periods = (ALL_YEARS,)  # "each year" after a question about one year
    subject = _new_subject(question, names)
    if isinstance(before, RecordRequest) and before.id is None:
        place, other = read_place(question, names)
        joins = re.match(r"(and|what about|how about|now|or|same)\b", text)
        if not (subject or periods or show or filters) or subject and not (joins and place):
            return None
        after = replace(before, period=_whole(periods) if periods else before.period,
                        each=show if show in ("year", "month") else
                        "year" if len(periods) > 1 else None if periods else before.each,
                        only=None if show in ("year", "month") else before.only)
        return replace(after, words=place, names=other) if place or other else after
    if subject or not (periods or show or filters):
        return None
    if isinstance(before, CardRequest):
        if not before.card.metrics or not fits(before.card, filters, metrics):
            return None
        return replace(before, periods=periods or before.periods,
                       filters=tuple((dict(before.filters) | filters).items()))
    if isinstance(before, Request):
        metric = metrics[before.metric]
        if show == TOTAL and not re.search(r"\btotal\b", text):
            show = None  # "how much in 2024?" keeps the way it was shown
        if any(dim not in metric.ask_by for dim in filters) or (show and show not in shows(metric)):
            return None
        after = replace(before, periods=periods or before.periods,
                        filters=before.filters | filters, show=show or before.show)
        if periods and not show and before.show != AVERAGE:
            after = _no_repeat(after)
        return after
    return None


def _whole(periods: tuple[Period, ...]) -> Period:
    first, last = periods[0], periods[-1]
    return first if first == last else Period(f"{first.label} to {last.label}", first.start, last.end)


def _no_repeat(request: Request) -> Request:
    """A list per year of one year is only its total."""
    one_year = all(p.start and p.start.year == p.end.year for p in request.periods)
    return replace(request, show=TOTAL) if request.show == "year" and one_year else request


def keep_period(found, question: str, before, today: dt.date):
    """ "What about my income?" after a question about 2025 is about 2025 too."""
    old = periods_of(before)
    if not old or old == (ALL_YEARS,) or read_periods(question, today) \
            or not re.match(r"(and|what about|how about|now|then|same)\b", question.lower().strip()):
        return found
    if isinstance(found, RecordRequest) and found.id is None:
        return replace(found, period=_whole(old))
    if isinstance(found, (Request, CardRequest)):
        return replace(found, periods=old)
    return found


# --- what to ask next ---------------------------------------------------------

def _one_year(periods: tuple[Period, ...]) -> bool:
    return len(periods) == 1 and _moved(periods[0], -1) is not None


def suggestions(request, metrics: dict[str, Metric]) -> list[str]:
    """Follow-ups that fit this answer, shown as buttons. Each one is a question
    follow_up() understands, so a button and typing do the same."""
    if isinstance(request, Request) and request.metric in metrics:
        metric, year = metrics[request.metric], _one_year(request.periods)
        found = [text for text, show in (("By month", "month"), ("Each year", "year"))
                 if show in shows(metric) and request.show != show]
        others = [f"By {dim}" for dim in ("category", "fund", "source")
                  if dim in metric.ask_by and dim not in request.filters and request.show != dim]
        return [*found[:1 if others else 2], *others[:1],
                *(["Compare with the year before"] if year else []),
                "How is that calculated?",
                *(["Show me the records"] if _records(request, metrics) else [])]
    if isinstance(request, RecordRequest) and request.id is None:
        if request.each:
            return ["Show me the records"]
        return [] if request.only else ["Each year", *(["The year before"]
                                                       if _one_year((request.period,)) else [])]
    if isinstance(request, CardRequest) and request.card.metrics and _one_year(request.periods):
        return ["Compare with the year before", "The year before"]
    if isinstance(request, ForecastRequest):
        return ["How is that calculated?"]
    if isinstance(request, PortfolioRequest):
        return portfolio.suggestions(request)
    if isinstance(request, StockRequest) and request.topic:
        return ["Why?"]
    return []
