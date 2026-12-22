"""Monthly savings e-mail with a password-protected PDF (2026-12-22).

    python -m jobs.savings_report --check-password   is the PDF password usable?
    python -m jobs.savings_report --send --date YYYY-MM-DD

Run by `./prod.sh savings-email`, inside the app container. Secrets come on
stdin, straight from macOS Keychain, never from .env, arguments or a file:
line 1 = Gmail address, line 2 = Gmail app password, line 3 = PDF password
(--check-password reads only the PDF password).

The subject and text of the e-mail hold no amounts, fund or account names;
those are only inside the AES-256 encrypted PDF. If anything is missing or
fails, nothing is sent, and what is printed (it goes to the log) never holds
an amount or a password.
"""
from __future__ import annotations

import argparse
import logging
import sys
from datetime import date
from email.message import EmailMessage

from jobs.gmail import deliver, read_credentials


def make_message(pdf: bytes, address: str, as_of: date) -> EmailMessage:
    message = EmailMessage()
    message["Subject"] = f"Your monthly report, {as_of:%B %Y}"
    message["From"] = address
    message["To"] = address
    message.set_content(
        "Your monthly report from the finance app is attached.\n\n"
        "Open the PDF with your report password.\n")
    message.add_attachment(pdf, maintype="application", subtype="pdf",
                           filename=f"report-{as_of:%Y-%m}.pdf")
    return message


def build_pdf(as_of: date, password: str) -> bytes:
    # Late imports: the app modules read the database settings at import time.
    from utils.funds import get_fund_settings
    from utils.marts import read_mart
    from utils.reference_data import get_summary_accounts
    from utils.savings_report import encrypted_pdf

    balances = read_mart("""
        SELECT fund AS fund_category, account_name, balance AS amount
        FROM {schema}.mart_current_saving_balances
    """)
    settings = get_fund_settings()
    # The helpers return empty lists when the database fails. Without the fund
    # types, House and Loans out would be added to your savings: stop instead.
    if balances is None or balances.empty or not settings or not get_summary_accounts():
        raise RuntimeError("Could not read the balances (try ./prod.sh dbt).")
    return encrypted_pdf(balances, settings, as_of, password)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--check-password", action="store_true")
    action.add_argument("--send", action="store_true")
    # The container runs on UTC; the Mac knows the owner's date.
    parser.add_argument("--date", type=date.fromisoformat, default=None)
    args = parser.parse_args(argv)

    from utils.savings_report import check_password

    try:
        credentials = read_credentials(sys.stdin) if args.send else None
        password = sys.stdin.readline().rstrip("\r\n")
        check_password(password)
    except ValueError as error:
        print(f"FAILED: {error}")
        return 2
    if credentials is None:
        return 0

    as_of = args.date or date.today()
    try:
        pdf = build_pdf(as_of, password)
    except Exception as error:  # noqa: BLE001 - only the type: a message could hold data
        print(f"FAILED: could not build the report ({type(error).__name__}). Nothing was sent. "
              "Check that the Current Saving Status page opens; if not, run ./prod.sh dbt.")
        return 1
    if not deliver(make_message(pdf, credentials[0], as_of), *credentials):
        return 1
    print("Savings report sent (encrypted PDF).")
    return 0


if __name__ == "__main__":
    logging.disable(logging.WARNING)  # Streamlit's "no runtime" notes
    sys.exit(main())
