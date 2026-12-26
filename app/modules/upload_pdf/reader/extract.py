"""One statement in, checked transactions out. The order of work:

1. rules read the lines (instant, any card);
2. the sums are compared with the totals printed on the statement;
3. only if that fails, or money lines are left over with no total to compare,
   the local AI reads the lines the rules could not place, and then, if a total
   still does not match, the lines whose amount is outside the amount column;
4. whatever still does not add up is reported, never hidden. So are rows whose
   shop is probably on another line: the sums cannot show those.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from decimal import Decimal

from modules.upload_pdf.reader import local_ai
from modules.upload_pdf.reader.checks import (
    MATCH, MISMATCH, NO_TOTAL, Check, check_totals, is_total_line,
)
from modules.upload_pdf.reader.parse import (
    Transaction, _clean, parse_statement, rows_to_check, same_text_on_most_rows, without_rows,
)
from modules.upload_pdf.reader.pdf_lines import Line, read_lines
from modules.upload_pdf.reader.values import find_dates, find_money


@dataclass
class StatementResult:
    transactions: list[Transaction]
    check: Check
    unclear: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    ai_rows: int = 0
    ai_problem: str | None = None
    shops_missing: bool = False
    rows_in_doubt: int = 0  # rows whose shop or date may be wrong although the sums match

    @property
    def expenses(self) -> list[Transaction]:
        """Purchases and refunds; payments to the card are not expenses."""
        return [t for t in self.transactions if not t.is_payment and t.amount != 0]

    @property
    def payments_left_out(self) -> int:
        return sum(t.is_payment for t in self.transactions)

    @property
    def needs_care(self) -> bool:
        """True when a person must compare the rows with the PDF."""
        return self.check.status != MATCH or self.shops_missing or self.rows_in_doubt > 0


def _with_undated_rows(transactions, unclear: list[Line]) -> list[Transaction]:
    """Some layouts print the date once for several rows. Read each undated
    line with one amount as a purchase on the date of the row above it. A line
    that prints a date of its own ("Bought Oct 11 for $24.20") is another layout."""
    extra = []
    for line in unclear:
        above = [t for t in transactions if t.line_number < line.number and t.page == line.page]
        money = find_money(line.text)
        items = _clean(line.text[:money[0].start])
        if above and len(money) == 1 and items and not find_dates(line.text):
            extra.append(replace(above[-1], items=items, amount=money[0].amount,
                                 line_number=line.number))
    return sorted([*transactions, *extra], key=lambda t: t.line_number)


def _read_outside_column(result: StatementResult, parsed, outside: list[Line], lines: list[Line],
                         ask) -> list[Line]:
    """Ask the AI about lines whose amount is not in the amount column (a second
    layout in one statement, or an advert). The rows are kept only if they bring
    the sum closer to the printed total without passing it. Returns the lines no row came from."""
    try:
        ai_rows = local_ai.read_with_ai(replace(parsed, unclear=outside), ask)
    except local_ai.LocalAIUnavailable as error:
        result.ai_problem = str(error)
        return outside
    except Exception as error:  # a model failure must not lose the rows already read
        result.ai_problem = f"The local AI stopped: {type(error).__name__}."
        return outside
    # An advert read as a purchase spoils the sum: also try without each row.
    for kept in (ai_rows, *(ai_rows[:i] + ai_rows[i + 1:] for i in range(len(ai_rows)))):
        together = sorted([*result.transactions, *kept], key=lambda t: t.line_number)
        check = check_totals(together, lines)
        if check.status == MATCH:
            ai_rows = kept
            break
    else:
        together = sorted([*result.transactions, *ai_rows], key=lambda t: t.line_number)
        check = check_totals(together, lines)
    gap, left = result.check.difference, check.difference
    if check.status != MATCH and not (0 < left < gap or gap < left < 0):
        return outside
    result.transactions, result.check = together, check
    result.ai_rows += len(ai_rows)
    taken = {t.line_number for t in ai_rows}
    return [line for line in outside if line.number not in taken]


def extract_from_lines(lines: list[Line], filename: str | None = None,
                       ask=local_ai.ask_model) -> StatementResult:
    parsed = parse_statement(lines, filename)
    parsed.unclear = [line for line in parsed.unclear if not is_total_line(line)]
    outside = [line for line in parsed.outside if not is_total_line(line)]
    rows, unclear = parsed.transactions, parsed.unclear
    check = check_totals(rows, lines)

    if check.status != MATCH and unclear:
        # Accepted only when it makes the statement add up to the cent.
        candidate = _with_undated_rows(rows, unclear)
        candidate_check = check_totals(candidate, lines)
        if candidate_check.status == MATCH:
            rows, check = candidate, candidate_check
            unclear = [u for u in unclear if u.number not in {t.line_number for t in rows}]

    result = StatementResult(rows, check, warnings=list(parsed.warnings))
    no_shops = same_text_on_most_rows(rows)
    if (check.status != MATCH and unclear) or no_shops:
        to_read = without_rows(parsed, lines) if no_shops else parsed
        try:
            ai_rows = local_ai.read_with_ai(to_read, ask)
        except local_ai.LocalAIUnavailable as error:
            result.ai_problem = str(error)
        except Exception as error:  # a model failure must not lose the rows already read
            result.ai_problem = f"The local AI stopped: {type(error).__name__}."
        else:
            together = sorted([*([] if no_shops else rows), *ai_rows], key=lambda t: t.line_number)
            new_check = check_totals(together, lines)
            # A second reading of good sums must keep them good.
            if not no_shops or new_check.status == MATCH:
                result.transactions, result.check = together, new_check
                result.ai_rows = len(ai_rows)
                taken = {t.line_number for t in ai_rows}
                unclear = [line for line in to_read.unclear if line.number not in taken]
                no_shops = same_text_on_most_rows(together)
    if result.check.status == MISMATCH and outside and not no_shops and not result.ai_problem:
        unclear += _read_outside_column(result, parsed, outside, lines, ask)
    else:
        unclear = [*unclear, *outside]
    if no_shops:
        result.warnings.append("Most rows have the same text, so the shop names may be missing. "
                               "Compare them with the PDF.")
        result.shops_missing = True
    elif doubtful := rows_to_check(result.transactions, parsed, lines):
        result.rows_in_doubt = len(doubtful)
        shown = "; ".join(f"{t.date or 'no date'} {t.items} ${t.amount:,.2f}" for t in doubtful)
        result.warnings.append("The shop name may be on the line above, and the date may be wrong. "
                               f"Compare these rows with the PDF: {shown}")
    if any(t.date is None for t in result.expenses):
        result.warnings.append("Some dates could not be read. Fill them in below.")
    result.unclear = [] if result.check.status == MATCH else [
        line.text for line in sorted(unclear, key=lambda line: line.number)]
    return result


def extract_statement(pdf_file, filename: str | None = None) -> StatementResult:
    return extract_from_lines(read_lines(pdf_file), filename)


def describe(result: StatementResult) -> str:
    """One sentence for the review page."""
    count = len(result.expenses)
    rows = f"{count} row{'' if count == 1 else 's'}"
    check = result.check
    if check.status == MATCH:
        return f"{rows}. Matches the printed total for {check.label} (${abs(check.printed):,.2f})."
    if check.status == NO_TOTAL:
        return (f"{rows}, ${check.read:,.2f} of purchases. No printed total was found, so "
                "compare this with the statement.")
    gap = check.difference or Decimal(0)
    return (f"{rows}, but the printed total for {check.label} is ${check.printed:,.2f} and the rows "
            f"add up to ${check.read:,.2f} (${abs(gap):,.2f} {'missing' if gap > 0 else 'too much'}).")
