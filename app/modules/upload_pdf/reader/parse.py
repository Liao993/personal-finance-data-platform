"""Turn statement lines into transactions, for any card layout.

No bank is named here. A transaction is a line that starts with a date and has
an amount in the amount column; the column is found from the page itself (the
place where most dated lines have an amount), so a moved column, a renamed
header, a new date format or a side panel does not need new code.

Lines that look like money but fit nowhere are returned as `unclear`, never
dropped in silence: checks.py and local_ai.py work on those.
"""
from __future__ import annotations

import datetime as dt
import re
from collections import Counter
from dataclasses import dataclass, field, replace
from decimal import Decimal

from modules.upload_pdf.reader.pdf_lines import Line
from modules.upload_pdf.reader.values import (
    FoundDate, FoundMoney, dashes_are_separators, date_at, find_dates, find_money,
)

COLUMN_TOLERANCE = 7      # points; a trailing "-" or "CR" shifts the digits a little
MAX_DESCRIPTION_LINES = 2  # extra lines a wrapped transaction may use

# Balances and totals printed on a statement: never a purchase.
SUMMARY_LINE = re.compile(
    r"^\W*(?:(?:your|total|new|previous|opening|closing|current|statement|account|ending|"
    r"credit|outstanding)\s+)*balance\b"
    r"|^\W*(?:sub-?\s?total|total)\s*(?:$|[$\d:(-]|of\b|for\b|purchases?|payments?|credits?|"
    r"charges?|interest|fees?|new\b|amount|activity|cash|debits?|transactions?)"
    r"|\bminimum\s+payment\b|\bcredit\s+limit\b|\bavailable\s+credit\b|\bamount\s+due\b",
    re.IGNORECASE,
)
# "Foreign currency USD 12.00 exchange rate 1.37": detail of the row above.
FOREIGN_DETAIL = re.compile(
    r"foreign\s+currenc|exchange\s+rate|taux\s+de\s+change|devise", re.IGNORECASE
)
PAYMENT = re.compile(
    r"\bpayment\b.*\b(?:thank|received|merci|from)\b|\bpaiement\b|^\W*(?:online\s+|automatic\s+|"
    r"pre-?authorized\s+)?payment\W*$",
    re.IGNORECASE,
)
_LEADING_REFERENCE = re.compile(r"\d{1,6}\s+(?=\S)")
_CREDIT_HEADER = re.compile(r"\b(?:credits?|payments?|paid|money\s+in)\b", re.IGNORECASE)
_AMOUNT_HEADER = re.compile(r"\b(?:amount|montant|debits?|charges?|purchases?|spent)\b",
                            re.IGNORECASE)
_BALANCE_HEADER = re.compile(r"\b(?:balance|solde)\b", re.IGNORECASE)
_PERIOD_WORDS = re.compile(r"statement|period|closing|relev[ée]|\bfrom\b.*\bto\b", re.IGNORECASE)
_DUE_WORDS = re.compile(r"\bdue\b|next\s+statement|expir|copyright|©", re.IGNORECASE)


@dataclass
class Transaction:
    date: dt.date | None
    items: str
    amount: Decimal
    page: int
    line_number: int = 0
    read_by: str = "rules"

    @property
    def is_payment(self) -> bool:
        """Money paid to the card, not an expense."""
        if PAYMENT.search(self.items):
            return True
        return self.amount < 0 and re.search(r"\bpayment\b", self.items, re.I) is not None


@dataclass
class ParsedStatement:
    transactions: list[Transaction]
    unclear: list[Line]
    unused: list[Line]  # every line no transaction came from (context for the AI)
    statement_end: dt.date | None
    warnings: list[str] = field(default_factory=list)
    day_first: bool = True
    dash_separators: bool = False  # "SHOP - $5.00" is not a refund
    outside: list[Line] = field(default_factory=list)  # like unclear, but not in the amount column


@dataclass
class _DatedLine:
    line: Line
    date: FoundDate
    body_start: int
    money: list[FoundMoney]


# --- When: statement period and day/month order ------------------------------

def _full_dates(lines: list[Line], day_first: bool) -> list[dt.date]:
    dates = []
    for line in lines:
        for found in find_dates(line.text):
            if found.year and (date := found.resolve(day_first, None)):
                dates.append(date)
    return dates


def find_statement_end(lines: list[Line], day_first: bool) -> dt.date | None:
    """Last day of the statement: the latest date printed next to a word such
    as 'statement', 'period' or 'closing' (the value may be one line below)."""
    near = []
    for index, line in enumerate(lines):
        if _PERIOD_WORDS.search(line.text) and not _DUE_WORDS.search(line.text):
            dates = _full_dates([line], day_first)
            if not dates and index + 1 < len(lines) and not _DUE_WORDS.search(lines[index + 1].text):
                dates = _full_dates([lines[index + 1]], day_first)
            near += dates
    return max(near) if near else None


def _find_year(lines: list[Line], filename: str | None) -> int | None:
    for text in [*(line.text for line in lines if not re.search(r"©|copyright", line.text, re.I)),
                 filename or ""]:
        if match := re.search(r"(?<!\d)(20\d{2})(?!\d)", text):
            return int(match[1])
    return None


def _is_day_first(dates: list[FoundDate]) -> tuple[bool, bool]:
    """(day first?, sure?) from every numeric date: 25/08 can only be day first."""
    numeric = [date for date in dates if date.a is not None]
    if any(date.a > 12 for date in numeric):
        return True, True
    if any(date.b > 12 for date in numeric):
        return False, True
    return True, not numeric


# --- Where: the amount column -------------------------------------------------

def _starts_with_date(line: Line) -> tuple[FoundDate, int] | None:
    """(transaction date, where the description starts); a reference number
    may come first and a posting date may follow."""
    text, position = line.text, 0
    date = date_at(text, 0)
    if date is None and (reference := _LEADING_REFERENCE.match(text)):
        position = reference.end()
        date = date_at(text, position)
    if date is None:
        return None
    end = date.end
    rest = re.match(r"\s*", text[end:]).end() + end
    if posted := date_at(text, rest):
        end = posted.end
    return date, end


def _header_kind(lines: list[Line], first: Line, left: float, right: float) -> str | None:
    """What the header above a column says: 'credit', 'amount' or 'balance'."""
    above = [line for line in lines if line.page == first.page]
    above = above[:next(i for i, line in enumerate(above) if line is first)]
    for line in reversed(above[-8:]):
        for kind, regex in (("balance", _BALANCE_HEADER), ("credit", _CREDIT_HEADER),
                            ("amount", _AMOUNT_HEADER)):
            for match in regex.finditer(line.text):
                # Column headers are bare words; a line with money is a summary.
                if not find_money(line.text) and (
                    line.x0(match.start()) <= right + 5 and line.x1(match.end()) >= left - 5
                ):
                    return kind
    return None


def _columns(lines: list[Line], dated: list[_DatedLine]) -> list[tuple[str, float, str | None]]:
    """Amount columns of one page, best first: (edge that lines up, x, header)."""
    points = [(row, money) for row in dated for money in row.money]
    if not points:
        return []

    def edge(which, row, money):
        return row.line.x1(money.number_end) if which == "right" else row.line.x0(money.number_start)

    found = []
    for which in ("right", "left"):
        remaining = sorted(edge(which, row, money) for row, money in points)
        while remaining:
            best = max(remaining, key=lambda x: sum(abs(x - y) <= COLUMN_TOLERANCE for y in remaining))
            members = [(r, m) for r, m in points if abs(edge(which, r, m) - best) <= COLUMN_TOLERANCE]
            remaining = [x for x in remaining if abs(x - best) > COLUMN_TOLERANCE]
            left = min(r.line.x0(m.number_start) for r, m in members)
            right = max(r.line.x1(m.number_end) for r, m in members)
            header = _header_kind(lines, dated[0].line, left, right)
            if header != "balance":
                rows = len({id(r) for r, _ in members})
                found.append((rows, header in {"amount", "credit"}, which == "right", best, which, header))
    found.sort(key=lambda c: c[:4], reverse=True)
    return [(which, x, header) for _, _, _, x, which, header in found]


def _amount_in_columns(line: Line, money: list[FoundMoney], columns) -> FoundMoney | None:
    """The row's amount: the one in the main column, else in a second
    (credits) column, else the only amount on the line."""
    credit_columns = [column for column in columns[1:] if column[2] == "credit"]
    for which, x, header in [*columns[:1], *credit_columns]:
        for candidate in money:
            at = (line.x1(candidate.number_end) if which == "right"
                  else line.x0(candidate.number_start))
            if abs(at - x) <= COLUMN_TOLERANCE:
                if header == "credit" and columns[0][2] != "credit" and candidate.amount > 0:
                    return FoundMoney(candidate.start, candidate.end, candidate.number_end,
                                      candidate.number_start, -candidate.amount)
                return candidate
    return money[0] if len(money) == 1 else None


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("$", " ")).strip(" -–−|")


# --- Putting it together --------------------------------------------------------

def parse_statement(lines: list[Line], filename: str | None = None) -> ParsedStatement:
    dated: dict[int, _DatedLine] = {}
    for index, line in enumerate(lines):
        line.number = index
        if start := _starts_with_date(line):
            date, body_start = start
            money = [m for m in find_money(line.text) if m.start >= body_start]
            if not SUMMARY_LINE.search(line.text[body_start:]):
                dated[index] = _DatedLine(line, date, body_start, money)

    dash_separators = dashes_are_separators([line.text for line in lines])
    warnings: list[str] = []
    row_dates = [row.date for row in dated.values()]
    day_first, sure = _is_day_first(row_dates)
    end = find_statement_end(lines, day_first)
    if not sure:
        if end:
            # Rows of one statement sit in the weeks before it ends.
            def in_period(first):
                days = [d.resolve(first, end) for d in row_dates]
                return sum(1 for d in days if d and 0 <= (end - d).days <= 45)
            day_first = in_period(True) >= in_period(False)
        else:
            warnings.append("Dates such as 05/06 could be day/month or month/day; "
                            "they were read as day/month.")
    end_for_year = end
    if end is None and any(date.year is None for date in row_dates):
        year = _find_year(lines, filename)
        if year:
            end_for_year = dt.date(year, 12, 31)
            months = {d.resolve(day_first, end_for_year).month for d in row_dates
                      if d.resolve(day_first, end_for_year)}
            if {1, 12} <= months:
                end_for_year = dt.date(year, 6, 30)
            warnings.append(f"No statement date was found, so the year {year} was assumed. "
                            "Check the dates.")
        else:
            warnings.append("No year was found on the statement. Fill in the dates.")

    columns_by_page = {}
    every_row = list(dated.values())
    for page in {row.line.page for row in every_row}:
        columns_by_page[page] = _columns(lines, [r for r in every_row if r.line.page == page])

    transactions: list[Transaction] = []
    used: set[int] = set()
    for index, row in dated.items():
        columns = columns_by_page[row.line.page]
        amount = _amount_in_columns(row.line, row.money, columns)
        text = row.line.text[row.body_start:amount.start if amount else None]
        parts, taken = [text], {index}
        if amount is None and not row.money:
            # The description wrapped: the amount is on one of the next lines.
            for offset in range(1, MAX_DESCRIPTION_LINES + 1):
                following = index + offset
                if following >= len(lines) or following in dated or (
                    lines[following].page != row.line.page
                    or SUMMARY_LINE.search(lines[following].text)
                ):
                    break
                line, money = lines[following], find_money(lines[following].text)
                amount = _amount_in_columns(line, money, columns) if money else None
                parts.append(line.text[:amount.start] if amount else line.text)
                taken.add(following)
                if amount or money:
                    break
        items = _clean(" ".join(parts))
        if amount and not items and len(taken) == 1:
            items = _clean(row.line.text[amount.end:])  # amount printed before the shop
        date = row.date.resolve(day_first, end_for_year)
        if amount is None or not items:
            continue
        used |= taken
        value = abs(amount.amount) if dash_separators and amount.loose_dash else amount.amount
        transactions.append(Transaction(date, items, value, row.line.page, index))

    unclear, outside = _unclear_lines(lines, used, columns_by_page, bool(transactions))
    unused = [line for index, line in enumerate(lines) if index not in used]
    return ParsedStatement(transactions, unclear, unused, end_for_year, warnings, day_first,
                           dash_separators, outside)


def same_text_on_most_rows(transactions: list[Transaction]) -> bool:
    """Four or more rows that mostly say the same ("Card ending 1234"): the
    shop is probably printed on another line. The sums cannot show this."""
    counts = Counter(t.items.lower() for t in transactions if not t.is_payment)
    total = sum(counts.values())
    return total >= 4 and max(counts.values()) * 2 > total


def without_rows(parsed: ParsedStatement, lines: list[Line]) -> ParsedStatement:
    """The same statement as if the rules had read nothing, for a second reading."""
    unclear, _ = _unclear_lines(lines, set(), {}, False, need_words=False)
    return replace(parsed, transactions=[], unused=lines, unclear=unclear, outside=[])


def rows_to_check(transactions: list[Transaction], parsed: ParsedStatement,
                  lines: list[Line]) -> list[Transaction]:
    """Rows whose shop is probably printed on the line above, where no row came
    from ("FLOWER MARKET" over "Bought Oct 11 for $24.20"). The sums cannot show
    this. Text above a row is often only the end of the row before it, so the
    row itself must look different from the others too."""
    unused = {line.number: line for line in parsed.unused}
    starts = {line.number: (line, line.x0(start[0].start))
              for line in lines if (start := _starts_with_date(line))}
    xs = [starts[t.line_number][1] for t in transactions if t.line_number in starts]
    usual = max(xs, key=lambda x: sum(abs(x - y) <= COLUMN_TOLERANCE for y in xs)) if xs else 0

    def looks_different(row: Transaction) -> bool:
        start = starts.get(row.line_number)
        return (row.read_by != "rules" or start is None or bool(find_dates(row.items))
                or abs(start[1] - usual) > COLUMN_TOLERANCE)

    found = []
    for row in transactions:
        above = unused.get(row.line_number - 1)
        if (row.is_payment or above is None or above.page != row.page or find_money(above.text)
                or not re.search(r"[A-Za-z]{3}", above.text) or SUMMARY_LINE.search(above.text)
                or FOREIGN_DETAIL.search(above.text) or _AMOUNT_HEADER.search(above.text)):
            continue
        # The AI may already have taken the shop from the line above.
        own = set(re.findall(r"\w+", lines[row.line_number].text.lower()))
        if set(re.findall(r"\w+", row.items.lower())) <= own and looks_different(row):
            found.append(row)
    return found


def _unclear_lines(lines, used, columns_by_page, found_rows: bool,
                   need_words: bool = True) -> tuple[list[Line], list[Line]]:
    """Lines with money that may be transactions the rules could not place:
    (likely ones, those whose amount is outside the amount column)."""
    unclear, outside = [], []
    for index, line in enumerate(lines):
        if index in used or SUMMARY_LINE.search(line.text) or FOREIGN_DETAIL.search(line.text):
            continue
        money = find_money(line.text)
        if not money or (need_words and found_rows and not re.search(r"[A-Za-z]{3}", line.text)):
            continue
        in_column = False
        for which, x, _ in columns_by_page.get(line.page, [])[:1]:
            in_column = any(
                abs((line.x1(m.number_end) if which == "right" else line.x0(m.number_start)) - x)
                <= COLUMN_TOLERANCE for m in money
            )
        if not found_rows or in_column or _starts_with_date(line):
            unclear.append(line)
        else:
            outside.append(line)
    return unclear, outside
