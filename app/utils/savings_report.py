"""The monthly savings report (2026-12-22): the Current Saving Status page
as a password-protected PDF, to read on a phone.

The numbers come from the page's own functions (build_pivot_table,
type_totals), so the PDF always equals the page. The layout is portrait with
short lists instead of the wide fund x account table: total, by kind of
saving, by account, then each fund with its accounts.

Security: amounts, fund and account names exist only inside the PDF, which is
built and encrypted (AES-256) in memory. ``encrypted_pdf`` is the only way
out of this module and refuses a weak password; nothing is written to disk.
"""
from __future__ import annotations

import io
import re
from datetime import date
from pathlib import Path
from xml.sax.saxutils import escape

import pandas as pd  # type: ignore

from modules.current_saving.component.Pivot_Table import (
    LABEL_COLUMN, build_pivot_table, negative_cells, type_totals,
)
from utils.formatting import money
from utils.funds import TYPE_LABELS, FundSetting

# The PDF sits in a mailbox, where a thief could try passwords without limit:
# length is what stops that.
MIN_PASSWORD_LENGTH = 12

Section = tuple[str, list[tuple[str, str, str]]]  # title, (kind, label, amount)


def check_password(password: str) -> None:
    """Raise ValueError when the PDF password is missing or too weak. The
    message never contains the password."""
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"The PDF password needs at least {MIN_PASSWORD_LENGTH} characters.")
    # Keychain hands back a password with accents or emoji as hex digits, which
    # would lock the PDF with something the owner never typed.
    if (not (password.isascii() and password.isprintable())
            or re.fullmatch(r"([0-9a-f]{2})+", password)):
        raise ValueError("The PDF password needs plain letters, digits and symbols "
                         "(no accents or emoji, and not only the characters 0-9 a-f).")


def report_sections(balances: pd.DataFrame, settings: list[FundSetting]) -> list[Section]:
    """The report as titled lists. Line kinds: "head" (a fund's total),
    "line" and "total"."""
    table = build_pivot_table(balances, settings).set_index(LABEL_COLUMN)
    accounts = [c for c in table.columns if c != "Total"]
    end = list(table.index).index("Total")
    saving, not_savings = table.iloc[:end], table.iloc[end + 1:]
    total = table.iloc[end]

    kinds = [("line", TYPE_LABELS[t], money(v))
             for t, v in type_totals(balances, settings).items()]
    by_account = [("line", a, money(total[a])) for a in accounts if total[a] != 0]
    total_line = ("total", "Total savings", money(total["Total"]))
    by_fund = []
    for fund, row in saving.iterrows():
        by_fund.append(("head", fund, money(row["Total"])))
        by_fund += [("line", a, money(row[a])) for a in accounts if row[a] != 0]
    sections = [("By kind of saving", [*kinds, total_line]),
                ("By account", [*by_account, total_line]),
                ("By fund, and where the money is", [*by_fund, total_line])]
    if len(not_savings):
        sections.append(("Not in the total", [
            ("line", label, money(row["Total"])) for label, row in not_savings.iterrows()]))
    return sections


def _plain_pdf(balances: pd.DataFrame, settings: list[FundSetting], as_of: date) -> bytes:
    import matplotlib  # type: ignore
    from reportlab.lib import colors  # type: ignore
    from reportlab.lib.enums import TA_RIGHT  # type: ignore
    from reportlab.lib.pagesizes import A5  # type: ignore
    from reportlab.lib.styles import ParagraphStyle  # type: ignore
    from reportlab.pdfbase import pdfmetrics  # type: ignore
    from reportlab.pdfbase.ttfonts import TTFont  # type: ignore
    from reportlab.platypus import (  # type: ignore
        Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
    )

    # DejaVu comes with matplotlib and is embedded: accents show on any phone.
    fonts = Path(matplotlib.get_data_path()) / "fonts" / "ttf"
    pdfmetrics.registerFont(TTFont("Report", str(fonts / "DejaVuSans.ttf")))
    pdfmetrics.registerFont(TTFont("Report-Bold", str(fonts / "DejaVuSans-Bold.ttf")))

    ink, grey, rule = colors.HexColor("#1f2933"), colors.HexColor("#5f6b7a"), colors.HexColor("#d5dae1")

    def style(name, size, bold=False, color=ink, **extra):
        return ParagraphStyle(name, fontName="Report-Bold" if bold else "Report", fontSize=size,
                              leading=size * 1.35, textColor=color, **extra)

    small = style("small", 9, color=grey)
    title = style("title", 11, color=grey)
    big = style("big", 25, bold=True)
    heading = style("heading", 13, bold=True, spaceBefore=16, spaceAfter=5, keepWithNext=1)
    left = {"line": style("l", 11, leftIndent=10), "head": style("h", 11, bold=True),
            "total": style("t", 11, bold=True)}
    right = {k: ParagraphStyle(f"{k}-r", parent=s, alignment=TA_RIGHT, leftIndent=0)
             for k, s in left.items()}

    sections = report_sections(balances, settings)
    story = [Paragraph(f"Total savings on {as_of:%B} {as_of.day}, {as_of.year}", title),
             Paragraph(sections[0][1][-1][2], big)]
    below_zero = negative_cells(build_pivot_table(balances, settings))
    if below_zero:
        story += [Spacer(1, 6), Paragraph(
            "Below $0, please check: " + escape("; ".join(below_zero)), small)]
    for name, lines in sections:
        story.append(Paragraph(escape(name), heading))
        rows = [[Paragraph(escape(str(label)), left[kind]), Paragraph(amount, right[kind])]
                for kind, label, amount in lines]
        table = Table(rows, colWidths=["62%", "38%"])
        look = [("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]
        look += [("LINEABOVE", (0, i), (-1, i), 0.6, rule)
                 for i, (kind, _, _) in enumerate(lines) if kind != "line"]
        # A fund's name never stays alone at the bottom of a page.
        look += [("NOSPLIT", (0, i), (-1, i + 1)) for i, (kind, _, _) in enumerate(lines)
                 if kind == "head" and i + 1 < len(lines)]
        table.setStyle(TableStyle(look))
        story.append(table)
    story += [Spacer(1, 14), Paragraph(
        "Same numbers as the Current Saving Status page. House is not shown: its "
        "deposits go to your default spending account.", small)]

    buffer = io.BytesIO()
    SimpleDocTemplate(buffer, pagesize=A5, title="Savings report", author="",
                      leftMargin=30, rightMargin=30, topMargin=30, bottomMargin=30).build(story)
    return buffer.getvalue()


def encrypted_pdf(balances: pd.DataFrame, settings: list[FundSetting], as_of: date,
                  password: str) -> bytes:
    """The report PDF, AES-256 encrypted with ``password``."""
    from pypdf import PasswordType, PdfReader, PdfWriter  # type: ignore

    check_password(password)
    writer = PdfWriter(clone_from=io.BytesIO(_plain_pdf(balances, settings, as_of)))
    writer.pdf_header = "%PDF-1.7"  # reportlab writes 1.3, older than AES-256
    writer.encrypt(password, algorithm="AES-256")
    buffer = io.BytesIO()
    writer.write(buffer)
    data = buffer.getvalue()
    # Last check before it leaves: locked without the password, opens with it.
    if (not PdfReader(io.BytesIO(data)).is_encrypted
            or PdfReader(io.BytesIO(data)).decrypt("") != PasswordType.NOT_DECRYPTED
            or PdfReader(io.BytesIO(data)).decrypt(password) == PasswordType.NOT_DECRYPTED):
        raise RuntimeError("The PDF is not encrypted correctly.")
    return data
