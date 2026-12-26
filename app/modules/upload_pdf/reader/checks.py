"""Compare what was read with the totals the bank printed on the statement.

This is what catches a changed layout: if a row is missed, read twice or read
with the wrong amount, the sums stop matching to the cent.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal

from modules.upload_pdf.reader.parse import Transaction, _starts_with_date
from modules.upload_pdf.reader.pdf_lines import Line
from modules.upload_pdf.reader.values import find_money

MATCH = "match"
MISMATCH = "mismatch"
NO_TOTAL = "no_total"

_LABELS = {
    "previous": r"(?:previous|opening|last)\s+(?:statement\s+|account\s+)?balance"
                r"|balance\s+(?:from|on)\s+(?:your\s+)?last\s+statement",
    "new": r"(?:new|closing|ending|current|statement|total\s+account)\s+(?:account\s+)?balance"
           r"|total\s+(?:new\s+)?balance",
    "purchases": r"(?:total\s+)?(?:new\s+)?(?:purchases?|charges)(?:\s*(?:&|and|/)\s*"
                 r"(?:debits?|charges|other\s+charges|adjustments))?"
                 r"|total\s+(?:new\s+)?(?:activity|transactions|debits)",
    "payments": r"(?:total\s+)?payments?(?:\s*(?:&|and|/|,)\s*(?:other\s+)?credits?)?",
    "cash": r"cash\s+advances?",
    "interest": r"(?:total\s+)?interest(?:\s+charges?)?",
    "fees": r"(?:other\s+)?fees?(?:\s*(?:&|and)\s*other\s+charges)?",
}
# A label starts the line (or follows other summary text) and is followed by
# its figure: "Purchases & debits $450.00", "+ Purchases: 450.00".
_LABEL_REGEX = {
    name: re.compile(rf"(?<![\w-])(?:{pattern})(?:\s*\([^)]*\))?\s*[:=]?\s*(?:[-+−–]\s*)?(?=[(-−–+$\s\d]*\d)",
                     re.IGNORECASE)
    for name, pattern in _LABELS.items()
}


@dataclass(frozen=True)
class Check:
    status: str
    read: Decimal                    # what the rows add up to
    printed: Decimal | None = None   # what the statement says
    label: str = ""

    @property
    def difference(self) -> Decimal | None:
        return None if self.printed is None else self.printed - self.read


def is_total_line(line: Line) -> bool:
    """True for "Purchases & debits $450.00": a printed total, not a purchase."""
    money = find_money(line.text)
    if len(money) != 1:
        return False
    return any(
        not re.search(r"\w", line.text[:match.start()])
        and not re.search(r"\w", line.text[match.end():money[0].number_start])
        for regex in _LABEL_REGEX.values() for match in regex.finditer(line.text)
    )


def find_totals(lines: list[Line]) -> dict[str, set[Decimal]]:
    """Every figure printed right after a known label (a statement often
    repeats them, and not every repeat means the same thing)."""
    totals: dict[str, set[Decimal]] = {name: set() for name in _LABELS}
    for line in lines:
        money = find_money(line.text)
        # On a transaction line only what follows its amount can be a total:
        # some statements print the summary in a panel beside the rows.
        begin = 0
        if _starts_with_date(line):
            begin = money[0].end if money else len(line.text)
        for name, regex in _LABEL_REGEX.items():
            for match in regex.finditer(line.text, begin):
                figure = next((m for m in money if m.number_start >= match.end()), None)
                between = line.text[match.end():figure.number_start] if figure else "x"
                if not re.search(r"[A-Za-z\d]", between):
                    totals[name].add(figure.amount)
    return totals


def check_totals(transactions: list[Transaction], lines: list[Line]) -> Check:
    totals = find_totals(lines)
    charges = sum((t.amount for t in transactions if t.amount > 0 and not t.is_payment), Decimal(0))
    refunds = sum((t.amount for t in transactions if t.amount < 0 and not t.is_payment), Decimal(0))
    paid = sum((-abs(t.amount) for t in transactions if t.is_payment), Decimal(0))
    net = charges + refunds + paid

    comparisons: list[tuple[str, Decimal, Decimal]] = []
    # Interest and fees are rows on some statements and only totals on others.
    extras = [Decimal(0)]
    for name in ("cash", "interest", "fees"):
        extras += [base + abs(extra) for base in extras for extra in totals[name] if extra]
    for purchases in totals["purchases"]:
        for extra in dict.fromkeys(extras):
            label = "purchases" + (" with interest and fees" if extra else "")
            comparisons.append((label, charges, abs(purchases) + extra))
    for previous in totals["previous"]:
        for new in totals["new"]:
            for extra in dict.fromkeys(extras):
                comparisons.append(("change in balance", net, new - previous - extra))

    if not comparisons:
        return Check(NO_TOTAL, charges)
    for label, read, printed in comparisons:
        # Zero equals zero proves nothing unless the statement is really empty.
        if read == printed and (transactions or label.startswith("purchases")):
            return Check(MATCH, read, printed, label)
    label, read, printed = min(comparisons, key=lambda c: (c[0] != "purchases", abs(c[1] - c[2])))
    return Check(MISMATCH, read, printed, label)
