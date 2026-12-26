"""Read the parts of a question that plain rules read best: when, which names.

Small models are weak at dates and at spelling names exactly, so the model is
never asked for them. No database, no model and no Streamlit here.
"""
from __future__ import annotations

import calendar
import datetime as dt
import re
from dataclasses import dataclass, field

MONTHS = {name.lower(): i for i, name in enumerate(calendar.month_name) if name}
MONTHS |= {name.lower(): i for i, name in enumerate(calendar.month_abbr) if name} | {"sept": 9}
_MONTH = r"\b(" + "|".join(sorted(MONTHS, key=len, reverse=True)) + r")\b\.?"
_YEAR = r"\b(20\d\d)\b"
NUMBERS = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "nine": 9, "twelve": 12}


@dataclass(frozen=True)
class Period:
    """First and last day, both None for all years."""

    label: str
    start: dt.date | None = None
    end: dt.date | None = None


ALL_YEARS = Period("all years")


def _month_end(year: int, month: int) -> dt.date:
    return dt.date(year, month, calendar.monthrange(year, month)[1])


def month_period(year: int, month: int) -> Period:
    return Period(f"{calendar.month_name[month]} {year}", dt.date(year, month, 1),
                  _month_end(year, month))


def year_period(year: int) -> Period:
    return Period(str(year), dt.date(year, 1, 1), dt.date(year, 12, 31))


def _months_back(today: dt.date, months: int) -> tuple[int, int]:
    index = today.year * 12 + today.month - 1 - months
    return index // 12, index % 12 + 1


def joined(first: Period, last: Period) -> Period:
    return Period(f"{first.label} to {last.label}", first.start, last.end)


def _named_periods(text: str, today: dt.date) -> list[Period]:
    """Every month and year written out, in order. A month without a year is
    the one of the next year mentioned, else the latest one that has started."""
    found = [(m.start(), "month", MONTHS[m[1]]) for m in re.finditer(_MONTH, text)
             # "may" is mostly a verb: a month only next to a year, "in" or "of".
             if m[1] != "may" or re.search(r"(\b(in|of|since|for|vs|to|and|from) may\b|may,? 20\d\d)",
                                           text[max(0, m.start() - 6):m.end() + 6])]
    found += [(m.start(), "year", int(m[1])) for m in re.finditer(_YEAR, text)]
    found += [(m.start(), "quarter", int(m[1])) for m in re.finditer(r"\bq([1-4])\b", text)]
    found.sort()
    periods, waiting = [], []

    def close(year: int | None) -> None:
        for kind, number in waiting:
            if kind == "month":
                on = year or (today.year if number <= today.month else today.year - 1)
                periods.append(month_period(on, number))
            else:
                on = year or today.year
                first, last = month_period(on, number * 3 - 2), month_period(on, number * 3)
                periods.append(Period(f"Q{number} {on}", first.start, last.end))
        waiting.clear()

    for _, kind, number in found:
        if kind != "year":
            waiting.append((kind, number))
        elif waiting:
            close(number)
        else:
            periods.append(year_period(number))
    close(None)
    return list(dict.fromkeys(periods))


def _relative_periods(text: str, today: dt.date) -> list[Period]:
    found = []
    for match in re.finditer(r"\b(this|current|last|previous) (month|year)\b", text):
        back = match[1] in ("last", "previous")
        if match[2] == "year":
            found.append(year_period(today.year - back))
        else:
            found.append(month_period(*_months_back(today, int(back))))
    if re.search(r"\b(ytd|year to date|so far this year)\b", text) and not found:
        found.append(year_period(today.year))
    return list(dict.fromkeys(found))


def read_periods(question: str, today: dt.date) -> list[Period]:
    """The period(s) asked about: several only when they are compared. Empty
    when the question names none."""
    text = question.lower()
    match = re.search(r"\b(?:last|past|previous) (\d+|" + "|".join(NUMBERS) + r") (month|year)s?\b",
                      text)
    if match:
        count = int(match[1]) if match[1].isdigit() else NUMBERS[match[1]]
        if match[2] == "year":
            return [joined(year_period(today.year - count + 1), year_period(today.year))]
        # Full months only: this month is not finished.
        first = month_period(*_months_back(today, count))
        return [joined(first, month_period(*_months_back(today, 1)))]
    if re.search(r"\b(all time|all years|every year|ever|overall|since the (start|beginning))\b", text):
        return [ALL_YEARS]
    periods = sorted(dict.fromkeys(_named_periods(text, today) + _relative_periods(text, today)),
                     key=lambda p: (p.start, p.end))
    if len(periods) == 1 and re.search(r"\b(since|from|after)\b", text) \
            and not re.search(r"\bfrom (my|the|a|funds?|saving)", text):
        return [Period(f"{periods[0].label} until now", periods[0].start,
                       _month_end(today.year, today.month))]
    if len(periods) == 2 and re.search(r"\b(from|between)\b.*\b(to|and|until|till)\b|\b(to|until|till|through)\b"
                                       r"|20\d\d ?[-–] ?20\d\d", text) \
            and not re.search(r"\b(vs|versus|compared?|than|difference)\b", text):
        return [joined(*periods)]
    return periods


# --- names from your own lists ------------------------------------------------

@dataclass(frozen=True)
class Names:
    """What can be filtered on, read from the database when the page opens."""

    categories: dict[str, str | None] = field(default_factory=dict)  # name -> chart key
    funds: dict[str, str] = field(default_factory=dict)              # name -> fund type
    sources: tuple[str, ...] = ()
    payers: tuple[str, ...] = ()
    trips: tuple[str, ...] = ()
    travel_categories: tuple[str, ...] = ()
    accounts: tuple[str, ...] = ()
    stores: tuple[str, ...] = ()  # items and notes of the expenses, in small letters


# Everyday words for the categories that have a fixed chart key (Admin).
# "Car" and "giving" are the same groups as on the Historical cards.
CATEGORY_WORDS = {
    r"grocer(y|ies)|supermarkets?": ("grocery",),
    r"eat(ing)? out|restaurants?|dining( out)?|take ?out|takeaway": ("food_outside",),
    r"food(?! outside)": ("grocery", "food_outside"),
    r"cars?": ("car", "gas"),
    r"gas|fuel|petrol": ("gas",),
    r"giving": ("donation", "gifts"),
    r"donat(ions?|ed?|ing)|charity": ("donation",),
    r"gifts?|presents?": ("gifts",),
    r"(cell|mobile)? ?phones?": ("cell_phone",),
    r"gym|sports?": ("exercise",),
    r"transit|bus(es)?": ("transportation",),
    r"courses?|tuition": ("education",),
}
# Too general to be read as a name.
NOT_NAMES = {"others", "other", "none", "(none)", "house", "traveling", "travel", "investment",
             "food", "income", "saving", "savings", "cash"}
FUND_WORDS = r"(funds?|savings?|balance|account|money)"
TRAVEL_WORDS = r"\b(trips?|travel\w*|vacations?|holidays?)\b"


def _words(name: str) -> str:
    return " ".join(re.findall(r"[^\W_]+", name.lower()))


def _says(text: str, name: str) -> bool:
    """The name is in the text as whole words, plural or not."""
    words = _words(name)
    if not words or words in NOT_NAMES:
        return False
    stem = re.escape(re.sub(r"(ing|s)$", "", words) if len(words) > 5 else words)
    return re.search(rf"\b{stem}(s|es|ing)?\b", text) is not None


def _fund_said(text: str, fund: str, fund_type: str) -> bool:
    if _says(text, fund):
        return True
    # "Medium-term Saving" is also "medium-term fund" or just "medium-term".
    short = re.sub(rf"\b{FUND_WORDS}$", "", _words(fund)).strip()
    if not short or short == _words(fund) or short in ("loans out",):
        return False
    stem = re.escape(short)
    if short.startswith("travel"):
        stem = r"travel(l?ing)?"
    ending = "" if fund_type in ("medium_term", "long_term") else rf" {FUND_WORDS}"
    return re.search(rf"\b{stem}{ending}\b", text) is not None


def read_names(question: str, names: Names) -> dict[str, tuple[str, ...]]:
    """{dimension: names} the question mentions, spelled as in your lists."""
    text = _words(question)
    found: dict[str, list[str]] = {}
    travel = bool(re.search(TRAVEL_WORDS, text))

    trips = [t for t in names.trips if _says(text, t)]
    if not trips:  # "the Vancouver trip" without its month
        trips = [t for t in names.trips if _says(text, re.sub(r"-\d{6}$", "", t))]
        dated = [t for t in trips if t[-4:] in question]
        trips = dated or trips
    if trips:
        found["trip"] = trips
    funds = [f for f, kind in names.funds.items() if _fund_said(text, f, kind)]
    if funds:
        found["fund"] = funds
        travel = travel and bool(trips)
    accounts = [a for a in names.accounts if _says(text, a)]
    if accounts:
        found["account_name"] = accounts
    if travel or trips:
        kinds = [c for c in names.travel_categories if _says(text, c)]
        if kinds:
            found["travel_category"] = kinds
        return {dim: tuple(values) for dim, values in found.items()}

    by_key = {key: name for name, key in names.categories.items() if key}
    categories = [c for c in names.categories if _says(text, c)]
    for pattern, keys in CATEGORY_WORDS.items():
        if re.search(rf"\b({pattern})\b", text):
            categories += [by_key[k] for k in keys if k in by_key]
    if categories:
        found["category"] = list(dict.fromkeys(categories))
    for dim, values in (("source", names.sources), ("payer", names.payers)):
        said = [v for v in values if _says(text, v)]
        if said:
            found[dim] = said
    return {dim: tuple(values) for dim, values in found.items()}


def is_follow_up(question: str) -> bool:
    """"And in 2024?", "what about gas?": same number, another period or name."""
    return re.match(r"\s*(and|what about|how about|same( thing)? (for|in)|now)\b.{0,40}$",
                    question.lower()) is not None


_SHOW_WORDS = {
    "category": r"categor(y|ies)", "fund": r"funds?", "source": r"(income )?sources?",
    "payer": r"payers?|employers?|compan(y|ies)", "trip": r"trips?",
    "account_name": r"accounts?", "month": r"months?", "year": r"years?",
}


def read_show(question: str) -> str | None:
    """How to show the answer, when the question says it outright: "by year",
    "each fund", "average", one number for "how much". None = the model decides."""
    text = _words(question)
    if re.search(r"\b(averages?|avg|on average|typical(ly)?|usually)\b", text):
        return "average"
    if re.search(r"\bmonth (by|over) month\b|\bmonthly (trend|breakdown)\b", text):
        return "month"
    if re.search(r"\byear (by|over) year\b|\b(yearly|over the years)\b", text):
        return "year"
    for show, words in _SHOW_WORDS.items():
        if re.search(rf"\b(by|per|each|every|for each|which|what|split into|all my) ({words})\b", text):
            # "per month" alone is an average; "a list" needs each / every / by.
            if show == "month" and re.search(r"\b(per|what) month\b", text):
                return "average" if "per month" in text else None
            if show == "year" and "what year" in text:
                return None
            return show
    if re.match(r"(and |so )?(how (much|many|big|often)|what (is|was|were|percent\w*)) ", text):
        return "total"
    return None
