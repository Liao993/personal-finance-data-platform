"""Find dates and amounts in one line of statement text, in any usual format."""
from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass
from decimal import Decimal

MONTHS = {
    name: number
    for number, names in enumerate(
        ("jan janv", "feb fev fév", "mar mars", "apr avr", "may mai", "jun juin",
         "jul juil", "aug aou aoû", "sep sept", "oct", "nov", "dec déc"),
        start=1,
    )
    for name in names.split()
}
_MONTH = (
    r"(?P<mon>jan(?:uary|v)?|feb(?:ruary)?|f[ée]v|mar(?:ch|s)?|apr(?:il)?|avr|may|mai|"
    r"june?|juin|july?|juil|aug(?:ust)?|ao[uû]t?|sept?(?:ember)?|oct(?:ober)?|"
    r"nov(?:ember)?|dec(?:ember)?|d[ée]c)\.?"
)
_DAY = r"(?P<day>0?[1-9]|[12]\d|3[01])"
_YEAR = r"(?P<year>20\d{2})"

_DATE_PATTERNS = [
    # 2026-08-09, 2026/08/09
    (rf"{_YEAR}[-/.](?P<m>0?[1-9]|1[0-2])[-/.]{_DAY}(?!\d)", "ymd"),
    # Aug 9, 2026 | AUG 09 | AUG09
    (rf"{_MONTH}\s?{_DAY}(?!\d)(?:,?\s{_YEAR}(?!\d))?", "text"),
    # 9 Aug 2026 | 09-AUG-26 | 09AUG
    (rf"{_DAY}[\s-]?{_MONTH}(?![a-z])(?:[\s,-]\s?{_YEAR}(?!\d)|-(?P<yy>\d{{2}})(?!\d))?", "text"),
    # 09/08, 08/09/26, 08/09/2026: day or month first is decided later
    (r"(?P<a>\d{1,2})/(?P<b>\d{1,2})(?:/(?P<y>20\d{2}|\d{2}))?(?![\d/])", "numeric"),
]
DATE_REGEXES = [(re.compile(p, re.IGNORECASE), kind) for p, kind in _DATE_PATTERNS]

# Cents are required: "20 items" and card numbers are not amounts.
MONEY_REGEX = re.compile(
    r"(?<![\d.,/])(?P<open>\()?(?P<sign>[-−–+])?\s?\$?\s?(?P<sign2>[-−–])?\s?"
    r"(?P<number>\d{1,3}(?:,\d{3})+\.\d{2}|\d+\.\d{2})(?![\d%])"
    r"(?P<tail>\$?[-−–](?![\w$])|\s\$?[-−–](?=\s*$)|\s?\$?\)|\s?\$?\s?CR\b)?"
)


@dataclass(frozen=True)
class FoundDate:
    """A date as printed. `a`/`b` are set while day/month order is unknown."""
    start: int
    end: int
    year: int | None = None
    month: int | None = None
    day: int | None = None
    a: int | None = None
    b: int | None = None

    def resolve(self, day_first: bool, statement_end: dt.date | None) -> dt.date | None:
        month, day = self.month, self.day
        if self.a is not None:
            day, month = (self.a, self.b) if day_first else (self.b, self.a)
        try:
            if self.year:
                return dt.date(self.year, month, day)
            if statement_end is None:
                return None
            # Rows never sit after the statement: December on a January
            # statement belongs to the year before.
            for year in (statement_end.year, statement_end.year - 1):
                try:
                    date = dt.date(year, month, day)
                except ValueError:  # 29 Feb
                    continue
                if date <= statement_end + dt.timedelta(days=5):
                    return date
        except ValueError:
            pass
        return None


@dataclass(frozen=True)
class FoundMoney:
    start: int       # first character, sign included
    end: int
    number_end: int  # last digit: what lines up in the column
    number_start: int
    amount: Decimal
    # Negative only because of a dash with a space after it: "- $5.00" is a
    # refund on one statement and "SHOP - $5.00" a separator on another.
    loose_dash: bool = False


def _date_from_match(match: re.Match, kind: str) -> FoundDate | None:
    groups = match.groupdict()
    where = {"start": match.start(), "end": match.end()}
    if kind == "numeric":
        a, b = int(groups["a"]), int(groups["b"])
        if not (1 <= a <= 31 and 1 <= b <= 31 and min(a, b) <= 12):
            return None
        year = int(groups["y"]) if groups["y"] else None
        if year and year < 100:
            year += 2000
        return FoundDate(**where, year=year, a=a, b=b)
    year = groups.get("year") or (f"20{groups['yy']}" if groups.get("yy") else None)
    if kind == "ymd":
        month = int(groups["m"])
    else:
        name = groups["mon"].lower()
        month = MONTHS.get(name) or MONTHS.get(name[:4]) or MONTHS[name[:3]]
    return FoundDate(**where, year=int(year) if year else None,
                     month=month, day=int(groups["day"]))


def date_at(text: str, position: int) -> FoundDate | None:
    """The date that starts exactly at `position`."""
    for regex, kind in DATE_REGEXES:
        match = regex.match(text, position)
        if match and (found := _date_from_match(match, kind)):
            return found
    return None


def find_dates(text: str) -> list[FoundDate]:
    found, position = [], 0
    while position < len(text):
        at_word_start = position == 0 or not text[position - 1].isalnum()
        date = date_at(text, position) if at_word_start else None
        if date:
            found.append(date)
            position = date.end
        else:
            position += 1
    return found


def find_money(text: str) -> list[FoundMoney]:
    found = []
    for match in MONEY_REGEX.finditer(text):
        tail = (match["tail"] or "").replace("$", "").strip()
        negative = (
            (match["sign"] or "+") != "+" or match["sign2"]
            or (match["open"] and tail == ")")
            or tail in {"-", "−", "–", "CR"}
        )
        amount = Decimal(match["number"].replace(",", ""))
        end = match.end() if tail else match.end("number")
        loose = bool(negative and match["sign"] and not match["sign2"] and not tail
                     and text[match.end("sign"):match.end("sign") + 1] == " ")
        found.append(FoundMoney(match.start(), end, match.end("number"), match.start("number"),
                                -amount if negative else amount, loose))
    return found


def dashes_are_separators(texts: list[str]) -> bool:
    """True when most amounts of a statement follow a loose dash: refunds are
    the exception on a statement, so there the dash is only punctuation."""
    money = [m for text in texts for m in find_money(text)]
    return sum(m.loose_dash for m in money) * 2 > len(money)
