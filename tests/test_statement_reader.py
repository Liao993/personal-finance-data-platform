"""Reading card statements: any layout, checked against the printed totals."""
import datetime as dt
import io
import socket
from decimal import Decimal

import fake_statements as fake
import pytest

from modules.upload_pdf.middle_layer.payment_guess import guess_payment_method
from modules.upload_pdf.pipeline.pipeline import rows_for_review
from modules.upload_pdf.reader import local_ai
from modules.upload_pdf.reader.checks import MATCH, MISMATCH, NO_TOTAL
from modules.upload_pdf.reader.extract import describe, extract_from_lines
from modules.upload_pdf.reader.pdf_lines import UnreadablePdf, read_lines
from modules.upload_pdf.reader.values import find_dates, find_money


def no_ai(text):
    raise AssertionError(f"The AI must not be asked: {text}")


def read(file, ask=no_ai):
    return extract_from_lines(read_lines(file), file.name, ask)


def as_rows(result):
    return [(str(t.date), t.items, str(t.amount)) for t in result.expenses]


# --- Layouts ------------------------------------------------------------------

def test_side_panel_text_is_not_mixed_into_rows():
    result = read(fake.side_panel())
    assert as_rows(result) == fake.SIDE_PANEL_EXPENSES
    assert result.payments_left_out == 1
    assert result.check.status == MATCH


def test_day_month_dates_over_two_pages():
    result = read(fake.day_month())
    assert as_rows(result) == [("2026-08-08", "SUPERSTORE CH", "40.00"),
                               ("2026-08-25", "GAS BAR 7", "52.30")]
    assert result.check.status == MATCH


def test_december_to_january_large_amounts_and_trailing_minus():
    """The old numbered parser lost amounts of 1,000 or more and refunds
    printed as 19.99-, and gave every row the first year on the page."""
    result = read(fake.numbered())
    assert as_rows(result) == [("2025-12-14", "GROCER #621 TOWN BC", "50.00"),
                               ("2026-01-03", "HARDWARE 88", "1019.99"),
                               ("2026-01-05", "HARDWARE 88 REFUND", "-19.99")]
    assert result.check.status == MATCH


def test_a_redesigned_statement_needs_no_new_code():
    result = read(fake.changed_layout())
    assert as_rows(result) == [("2026-09-02", "NOODLE BAR", "12.10"),
                               ("2026-09-05", "DENTAL CLINIC", "150.00"),
                               ("2026-09-09", "CAR WASH", "9.00")]
    assert result.check.status == MATCH


def test_date_printed_once_for_several_rows():
    file = fake.pdf([
        [(40, "Statement period Mar 1, 2026 to Mar 31, 2026")],
        [(40, "Purchases $36.00")],
        [(40, "Mar 3"), (160, "BAKERY"), fake.right(400, "$11.00")],
        [(160, "PHARMACY"), fake.right(400, "$25.00")],
    ])
    result = read(file)
    assert as_rows(result) == [("2026-03-03", "BAKERY", "11.00"),
                               ("2026-03-03", "PHARMACY", "25.00")]


def test_description_wrapped_over_two_lines():
    file = fake.pdf([
        [(40, "Statement period Mar 1, 2026 to Mar 31, 2026")],
        [(40, "Mar 3"), (160, "BAKERY"), fake.right(400, "$11.00")],
        [(40, "Mar 4"), (160, "A VERY LONG SHOP NAME")],
        [(160, "TORONTO ON"), fake.right(400, "$8.00")],
    ])
    assert as_rows(read(file))[1] == ("2026-03-04", "A VERY LONG SHOP NAME TORONTO ON", "8.00")


def test_credits_in_their_own_column_are_negative():
    file = fake.pdf([
        [(40, "Statement period Mar 1, 2026 to Mar 31, 2026")],
        [(40, "Date"), (160, "Description"), fake.right(400, "Charges"), fake.right(480, "Credits")],
        [(40, "Mar 3"), (160, "BAKERY"), fake.right(400, "11.00")],
        [(40, "Mar 4"), (160, "TOOL SHOP"), fake.right(400, "30.00")],
        [(40, "Mar 5"), (160, "TOOL SHOP"), fake.right(480, "30.00")],
    ])
    assert [row[2] for row in as_rows(read(file))] == ["11.00", "30.00", "-30.00"]


# --- Catching what goes wrong -------------------------------------------------

def test_a_missing_amount_is_reported():
    file = fake.pdf([
        [(40, "Statement period Mar 1, 2026 to Mar 31, 2026")],
        [(40, "Purchases $36.00")],
        [(40, "Mar 3"), (160, "BAKERY"), fake.right(400, "$11.00")],
    ])
    result = read(file)
    assert result.check.status == MISMATCH
    assert result.check.difference == Decimal("25.00")
    assert result.needs_care and "$25.00 missing" in describe(result)


def test_no_printed_total_is_not_called_a_match():
    file = fake.pdf([
        [(40, "Statement period Mar 1, 2026 to Mar 31, 2026")],
        [(40, "Mar 3"), (160, "BAKERY"), fake.right(400, "$11.00")],
    ])
    result = read(file)
    assert result.check.status == NO_TOTAL and result.needs_care


def test_scans_and_broken_files_say_why():
    with pytest.raises(UnreadablePdf, match="scan"):
        read_lines(fake.pdf([]))
    with pytest.raises(UnreadablePdf, match="could not be opened"):
        read_lines(io.BytesIO(b"not a pdf"))


# --- Local AI: asked last, never trusted blindly ------------------------------

GOOD_REPLY = "Oct 4 | FLOWER MARKET | 24.20\nOct 9 | BIKE REPAIR CO | 40.00"


def test_ai_reads_what_the_rules_cannot():
    result = read(fake.stacked(), ask=lambda text: GOOD_REPLY)
    assert as_rows(result) == [("2026-10-04", "FLOWER MARKET", "24.20"),
                               ("2026-10-09", "BIKE REPAIR CO", "40.00")]
    assert result.check.status == MATCH and result.ai_rows == 2 and result.unclear == []


@pytest.mark.parametrize("reply", [
    "Oct 4 | FLOWER MARKET | 99.99",           # amount not printed
    "Oct 4 | FAMOUS COFFEE CHAIN | 24.20",     # shop not printed
    "Oct 4 | BIKE REPAIR CO | 24.20",          # shop printed next to another amount
    "Oct 4 | 24.20",                           # wrong shape
    "NONE",
    "Sure! Here are the transactions:",
])
def test_ai_rows_that_are_not_on_the_statement_are_dropped(reply):
    result = read(fake.stacked(), ask=lambda text: reply)
    assert result.expenses == [] and result.check.status == MISMATCH
    assert len(result.unclear) == 2


def test_ai_cannot_use_one_amount_twice_or_change_the_date():
    reply = "Oct 7 | FLOWER MARKET | -24.20\nOct 4 | FLOWER MARKET | 24.20"
    result = read(fake.stacked(), ask=lambda text: reply)
    assert as_rows(result) == [("2026-10-04", "FLOWER MARKET", "24.20")]


def three_lines():
    lines = [[(40, "Statement period Oct 1, 2026 to Oct 31, 2026")], [(40, "Purchases $100.00")]]
    for day, shop in enumerate(["BAKERY", "FLORIST", "GARAGE", "CINEMA"], start=2):
        lines += [[(40, shop)], [(40, f"Oct {day}, 2026 Card ending 1234")], [(40, "$25.00")]]
    return fake.pdf(lines)


def test_right_sums_with_the_wrong_shops_are_read_again():
    def ask(text):
        return "\n".join(f"? | {block.splitlines()[0]} | 25.00" for block in text.split("\n\n"))
    result = read(three_lines(), ask=ask)
    assert [t.items for t in result.expenses] == ["BAKERY", "FLORIST", "GARAGE", "CINEMA"]
    assert str(result.expenses[0].date) == "2026-10-02" and not result.needs_care


def test_wrong_shops_need_care_when_the_ai_cannot_help():
    result = read(three_lines(), ask=lambda text: "NONE")
    assert result.check.status == MATCH and result.needs_care


def test_a_dash_between_shop_and_amount_is_not_a_refund():
    file = fake.pdf([[(40, "Statement period Oct 1, 2026 to Oct 31, 2026")]] + [
        [(40, f"Oct {day} SHOP {day} - $5.00")] for day in (2, 3, 4)])
    assert [row[2] for row in as_rows(read(file))] == ["5.00", "5.00", "5.00"]


def test_reading_a_statement_opens_no_connection(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("a statement reader must not use the network")
    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    assert read(fake.side_panel()).check.status == MATCH


def test_missing_model_keeps_the_rows_and_says_so(monkeypatch, tmp_path):
    monkeypatch.setattr(local_ai, "MODEL_DIR", tmp_path)
    result = read(fake.stacked(), ask=local_ai.ask_model)
    assert result.ai_problem == "The local AI model is not installed."
    assert result.check.status == MISMATCH


# --- Values --------------------------------------------------------------------

@pytest.mark.parametrize("text", ["2026-08-09", "Aug 9, 2026", "AUG 09 2026", "9 Aug 2026",
                                  "09-AUG-26", "09/08/2026", "09/08/26", "August 9 2026"])
def test_date_formats(text):
    (found,) = find_dates(text)
    assert found.resolve(True, None) == dt.date(2026, 8, 9)


@pytest.mark.parametrize("text, amount", [
    ("$1,930.21", "1930.21"), ("- $ 1,930.21", "-1930.21"), ("-$5.00", "-5.00"),
    ("$-5.00", "-5.00"), ("5.00-", "-5.00"), ("5.00 CR", "-5.00"), ("(5.00)", "-5.00"),
    ("−5.00", "-5.00"), ("SHOP $5.00 - on Oct 2", "5.00"), ("5.00 -", "-5.00"),
])
def test_amount_formats(text, amount):
    assert [m.amount for m in find_money(text)] == [Decimal(amount)]


def test_rates_and_counts_are_not_amounts():
    assert find_money("19.99% rate 1.370000 on 20 items") == []


# --- Review rows -----------------------------------------------------------------

def test_review_rows_get_card_category_file_and_a_note_for_real_repeats():
    file = fake.pdf([
        [(40, "Statement period Mar 1, 2026 to Mar 31, 2026")],
        [(40, "Mar 3"), (160, "SUPERSTORE BC"), fake.right(400, "$3.00")],
        [(40, "Mar 3"), (160, "SUPERSTORE BC"), fake.right(400, "$3.00")],
        [(40, "Mar 4"), (160, "UNKNOWN SHOP BC"), fake.right(400, "$8.00")],
    ])
    table = rows_for_review(read(file), "Card A", "march.pdf")
    assert table["category"].tolist() == ["Grocery", "Grocery", "Not Categorized"]
    assert table["source_notes"].fillna("").tolist() == ["", "Same-day purchase 2", ""]
    assert set(table["payment_method"]) == {"Card A"}
    assert set(table["injection_source"]) == {"march.pdf"}


def test_payment_method_guess():
    methods = ["Card A", "Card_Red", "Cash"]
    assert guess_payment_method("card red march.pdf", "Card A", methods) == "Card_Red"
    assert guess_payment_method("march.pdf", "Welcome to CARD A", methods) == "Card A"
    assert guess_payment_method("march.pdf", "cashback", methods) is None
