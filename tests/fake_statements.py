"""Fake card statements as real PDF files, for the reader tests.

Everything is invented. `pdf()` writes a minimal PDF by hand (text at x, y in
a fixed-width font), so the tests need no extra library.
"""
from __future__ import annotations

import io

CHAR = 4.8  # width of one Courier character at size 8


def right(x: float, text: str) -> tuple[float, str]:
    """Text whose right edge is at x, like an amount column."""
    return x - CHAR * len(text), text


def pdf(*pages: list[list[tuple[float, str]]]) -> io.BytesIO:
    """Each page is a list of lines; each line a list of (x, text)."""
    objects = ["<< /Type /Catalog /Pages 2 0 R >>", "",
               "<< /Type /Font /Subtype /Type1 /BaseFont /Courier /Encoding /WinAnsiEncoding >>"]
    kids = []
    for lines in pages:
        text = []
        for number, line in enumerate(lines):
            for x, words in line:
                safe = words.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")
                text.append(f"BT /F1 8 Tf {x:.1f} {760 - number * 12} Td ({safe}) Tj ET")
        stream = "\n".join(text)
        objects.append(f"<< /Length {len(stream.encode('cp1252'))} >>\nstream\n{stream}\nendstream")
        objects.append("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                       f"/Resources << /Font << /F1 3 0 R >> >> /Contents {len(objects)} 0 R >>")
        kids.append(f"{len(objects)} 0 R")
    objects[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>"
    out, offsets = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{body}\nendobj\n".encode("cp1252")
    start = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += "".join(f"{offset:010d} 00000 n \n" for offset in offsets).encode()
    out += f"trailer << /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{start}\n%%EOF".encode()
    file = io.BytesIO(out)
    file.name = "fake_statement.pdf"
    return file


def _rows(rows, amount_x=400, gap=60, dollar=True):
    return [
        [(40, first), (40 + gap, second), (40 + 2 * gap, shop),
         right(amount_x, ("-" if amount < 0 else "") + ("$" if dollar else "") + f"{abs(amount):,.2f}")]
        for first, second, shop, amount in rows
    ]


def side_panel():
    """AUG 09-style dates, a refund, a foreign purchase, a payment, and a
    panel on the right whose text lands on the same lines as the rows."""
    lines = [
        [(40, "FAKE BANK CARD"), (430, "Contact us")],
        [(40, "STATEMENT FROM JUL 10, 2026 TO AUG 9, 2026"), (430, "1-800-555-0100")],
        [(40, "TRANSACTION"), (100, "POSTING"), (160, "ACTIVITY DESCRIPTION"), right(400, "AMOUNT ($)")],
    ] + _rows([
        ("JUL 11", "JUL 13", "CORNER GROCER OTTAWA ON", 1234.56),
        ("JUL 12", "JUL 13", "COFFEE HOUSE 12", 4.75),
        ("JUL 15", "JUL 15", "PAYMENT - THANK YOU / PAIEMENT - MERCI", -500.00),
        ("JUL 20", "JUL 21", "BOOKSHOP ONLINE", 27.40),
        ("AUG 02", "AUG 04", "SHOE STORE RETURN", -60.00),
    ])
    lines[3] += [(430, "Previous balance $500.00")]
    lines[4] += [(430, "Payments & credits -$560.00")]
    lines[5] += [(430, "Purchases & debits $1,266.71")]
    lines[6] += [(430, "Interest $0.00")]
    lines.insert(7, [(160, "Foreign Currency-USD 20.00 Exchange rate-1.370000")])
    lines += [[(40, "NEW BALANCE $1,206.71")], [(40, "Credit limit $5,000.00")]]
    return pdf(lines)


SIDE_PANEL_EXPENSES = [
    ("2026-07-11", "CORNER GROCER OTTAWA ON", "1234.56"),
    ("2026-07-12", "COFFEE HOUSE 12", "4.75"),
    ("2026-07-20", "BOOKSHOP ONLINE", "27.40"),
    ("2026-08-02", "SHOE STORE RETURN", "-60.00"),
]


def day_month():
    """25/08-style dates and $ signs, over two pages."""
    first = [
        [(40, "Statement date: Sep 5, 2026")],
        [(40, "Previous balance $100.00")],
        [(40, "Payments $100.00")],
        [(40, "Purchases $92.30")],
        [(40, "New balance $92.30")],
        [(40, "Date"), (100, "Posted"), (160, "Description"), right(400, "Amount ($)")],
    ] + _rows([("08/08", "10/08", "SUPERSTORE CH", 40.00),
               ("12/08", "12/08", "PAYMENT", -100.00)])
    second = _rows([("25/08", "26/08", "GAS BAR 7", 52.30)])
    return pdf(first, second)


def numbered():
    """Reference numbers, no $ and trailing minus signs, December to January."""
    rows = _rows([("Dec 14", "Dec 16", "GROCER #621 TOWN BC", 50.00),
                  ("Jan 3", "Jan 4", "HARDWARE 88", 1019.99)], dollar=False)
    rows.append([(40, "Jan 5"), (100, "Jan 5"), (160, "HARDWARE 88 REFUND"), right(404.8, "19.99-")])
    rows.append([(40, "Jan 6"), (100, "Jan 6"), (160, "PAYMENT FROM 1234"), right(404.8, "75.00-")])
    rows = [[(10, f"{n:03d}"), *row] for n, row in enumerate(rows, start=1)]
    return pdf([
        [(40, "Statement period Dec 13, 2025 - Jan 12, 2026")],
        [(40, "Purchases/charges 1,069.99")],
    ] + rows)


def changed_layout():
    """What a redesign may do: ISO dates, one date column, amount moved next to
    the date, no currency sign, new wording, a longer shop name on two lines."""
    return pdf([
        [(40, "Account activity")],
        [(40, "Closing date 2026-09-30")],
        [(40, "Total transactions 171.10")],
        [(40, "Date"), right(200, "Spent"), (230, "Where")],
        [(40, "2026-09-02"), right(200, "12.10"), (230, "NOODLE BAR")],
        [(40, "2026-09-05"), right(200, "150.00"), (230, "DENTAL CLINIC")],
        [(40, "2026-09-09"), right(200, "9.00"), (230, "CAR WASH")],
    ])


def stacked():
    """A layout the rules cannot read: one value per line, shop first."""
    return pdf([
        [(40, "Statement closing Oct 31, 2026")],
        [(40, "Total purchases $64.20")],
        [(40, "FLOWER MARKET")], [(40, "Bought Oct 4 for $24.20")],
        [(40, "BIKE REPAIR CO")], [(40, "Bought Oct 9 for $40.00")],
    ])


def mixed_layouts(*, in_column: bool):
    """Normal rows with two-line purchases between them. in_column: the
    two-line amounts line up with the others; otherwise they sit elsewhere."""
    def two_lines(shop, day, amount):
        if in_column:
            return [[(160, shop)], [(160, f"Bought Oct {day} for"), right(400, amount)]]
        return [[(40, shop)], [(40, f"Bought Oct {day} for {amount}")]]

    normal = _rows([("Oct 2", "Oct 3", "BAKERY", 11.00), ("Oct 5", "Oct 6", "CINEMA", 30.00),
                    ("Oct 20", "Oct 21", "GARAGE", 50.00)])
    return pdf([
        [(40, "Statement period Oct 1, 2026 to Oct 31, 2026")],
        [(40, "Purchases $155.20")],
        [(40, "Date"), (100, "Posted"), (160, "Description"), right(400, "Amount")],
        normal[0], normal[1],
        *two_lines("FLOWER MARKET", 11, "$24.20"), *two_lines("BIKE REPAIR CO", 14, "$40.00"),
        normal[2],
        [(40, "Refer a friend and save $75.00")],
    ])


MIXED_EXPENSES = [
    ("2026-10-02", "BAKERY", "11.00"), ("2026-10-05", "CINEMA", "30.00"),
    ("2026-10-11", "FLOWER MARKET", "24.20"), ("2026-10-14", "BIKE REPAIR CO", "40.00"),
    ("2026-10-20", "GARAGE", "50.00"),
]
