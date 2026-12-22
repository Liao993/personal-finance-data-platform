"""Monthly savings e-mail (2026-12-22): same numbers as the Current Saving
page, amounts and names only inside an encrypted PDF, nothing sent on doubt."""
import io
from datetime import date
from decimal import Decimal

import pandas as pd
import pytest
from pypdf import PasswordType, PdfReader

from jobs import savings_report as job
from modules.current_saving.component import Pivot_Table as pt
from utils import savings_report as sr
from utils.funds import FundSetting

PASSWORD = "correct horse battery"
AS_OF = date(2026, 12, 22)
SETTINGS = [
    FundSetting("Emergency", "emergency", display_order=10),
    FundSetting("Retirement & Co", "long_term", display_order=30),
    FundSetting("House", "house", display_order=80),
    FundSetting("Loans out", "loans", display_order=90),
]
BALANCES = pd.DataFrame(
    [("Main Chequing", "Emergency", "1000.10"), ("TFSA Growth", "Emergency", "200.20"),
     ("TFSA Growth", "Retirement & Co", "3000.00"), ("Main Chequing", "House", "77777.00"),
     ("Main Chequing", "Loans out", "555.00")],
    columns=["account_name", "fund_category", "amount"],
).assign(amount=lambda d: d["amount"].map(Decimal))


@pytest.fixture(autouse=True)
def accounts(monkeypatch):
    monkeypatch.setattr(pt, "get_summary_accounts", lambda: [
        ("Main Chequing", "Chequing"), ("TFSA Growth", "TFSA")])
    monkeypatch.setattr(pt, "get_default_spending_account", lambda: "Main Chequing")


def test_sections_match_the_page():
    sections = dict(sr.report_sections(BALANCES, SETTINGS))
    total = ("total", "Total savings", "$4,200.30")
    assert sections["By account"] == [
        ("line", "Chequing", "$1,000.10"), ("line", "TFSA", "$3,200.20"), total]
    assert sections["By fund, and where the money is"] == [
        ("head", "Emergency", "$1,200.30"), ("line", "Chequing", "$1,000.10"),
        ("line", "TFSA", "$200.20"), ("head", "Retirement & Co", "$3,000.00"),
        ("line", "TFSA", "$3,000.00"), total]
    assert sections["Not in the total"] == [("line", "Loans out (owed to you)", "$555.00")]
    page = pt.build_pivot_table(BALANCES, SETTINGS).set_index("Fund")
    assert page.loc["Total", "Total"] == Decimal("4200.30")


def test_pdf_opens_only_with_the_password():
    data = sr.encrypted_pdf(BALANCES, SETTINGS, AS_OF, PASSWORD)
    for secret in (b"Emergency", b"4,200.30", b"Savings report", PASSWORD.encode()):
        assert secret not in data
    assert b"/AESV3" in data  # AES-256
    for wrong in ("", "wrong password"):
        assert PdfReader(io.BytesIO(data)).decrypt(wrong) == PasswordType.NOT_DECRYPTED
    reader = PdfReader(io.BytesIO(data))
    assert reader.decrypt(PASSWORD) != PasswordType.NOT_DECRYPTED
    text = "\n".join(page.extract_text() for page in reader.pages)
    assert "$4,200.30" in text and "Retirement & Co" in text and "December 22, 2026" in text
    assert "77,777" not in text


@pytest.mark.parametrize("password", ["", "short", "motdepasse très long", "c3a9" * 5])
def test_weak_or_unusable_passwords_are_refused(password):
    # The last one is how Keychain hands back a password with accents.
    with pytest.raises(ValueError) as error:
        sr.encrypted_pdf(BALANCES, SETTINGS, AS_OF, password)
    assert not password or password not in str(error.value)


def test_email_shows_nothing_private_outside_the_pdf():
    message = job.make_message(b"%PDF-locked", "me@example.com", AS_OF)
    assert message["From"] == message["To"] == "me@example.com"
    attachment, = message.iter_attachments()
    assert attachment.get_content_type() == "application/pdf"
    visible = message["Subject"] + message.get_body().get_content() + attachment.get_filename()
    assert "$" not in visible
    for name in ("Emergency", "Retirement", "Chequing", "TFSA", "saving"):
        assert name not in visible


def _run(monkeypatch, stdin, balances=BALANCES, settings=SETTINGS):
    from utils import funds, marts, reference_data

    sent = []
    monkeypatch.setattr("sys.stdin", io.StringIO(stdin))
    monkeypatch.setattr(marts, "read_mart", lambda sql: balances)
    monkeypatch.setattr(funds, "get_fund_settings", lambda: settings)
    monkeypatch.setattr(reference_data, "get_summary_accounts", lambda: [("a", "a")])
    monkeypatch.setattr(job, "deliver", lambda *args: sent.append(args) or True)
    return job.main(["--send", "--date", "2026-12-22"]), sent


def test_job_sends_the_locked_pdf_and_logs_nothing_private(monkeypatch, capsys):
    code, sent = _run(monkeypatch, f"me@example.com\nabcd efgh\n{PASSWORD}\n")
    assert code == 0 and sent[0][1:] == ("me@example.com", "abcdefgh")
    attachment, = sent[0][0].iter_attachments()
    assert PdfReader(io.BytesIO(attachment.get_content())).is_encrypted
    out = capsys.readouterr().out
    assert "$" not in out and PASSWORD not in out and "abcdefgh" not in out


@pytest.mark.parametrize("stdin, balances, settings", [
    ("me@example.com\napp\n", BALANCES, SETTINGS),                 # no PDF password
    (f"me@example.com\napp\n{PASSWORD}\n", None, SETTINGS),        # views missing
    (f"me@example.com\napp\n{PASSWORD}\n", BALANCES, []),          # fund types unknown
])
def test_job_sends_nothing_on_doubt(monkeypatch, stdin, balances, settings):
    code, sent = _run(monkeypatch, stdin, balances, settings)
    assert code != 0 and sent == []
