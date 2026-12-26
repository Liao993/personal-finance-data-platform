"""Daily price fetch + "what to buy" e-mail (2026-12-21).

    python -m jobs.daily_report            fetch prices, print the report
    python -m jobs.daily_report --send     fetch prices, e-mail the report
                                           when there is a buy signal
    python -m jobs.daily_report --no-fetch use the prices already saved
    python -m jobs.daily_report --send --test-email
                                           send one e-mail now, even without
                                           a signal (checks the setup)

Run by `./prod.sh prices-scheduled` (the launchd job from
`./prod.sh schedule-prices`), inside the app container.

E-mail security: the Gmail address and app password are NOT in the repo, in
.env files or in Docker. They live in macOS Keychain; prod.sh reads them at
send time and pipes them on stdin (line 1 = address, line 2 = app password),
so they never show in a command line, an environment variable or a log. The
mail goes from that address to itself over SMTPS (TLS, port 465). It holds no
$ amounts, units or account names (see utils/daily_report.py).
"""
from __future__ import annotations

import argparse
import sys
from datetime import date
from email.message import EmailMessage

from jobs.gmail import deliver, read_credentials


def make_message(report: dict, address: str) -> EmailMessage:
    message = EmailMessage()
    message["Subject"] = report["subject"]
    message["From"] = address
    message["To"] = address
    message.set_content(report["text"])
    message.add_alternative(report["html"], subtype="html")
    return message


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--send", action="store_true",
                        help="e-mail the report (address + app password on stdin)")
    parser.add_argument("--no-fetch", action="store_true",
                        help="skip the price fetch, use the saved prices")
    parser.add_argument("--test-email", action="store_true",
                        help="with --send: send even when there is no buy signal")
    args = parser.parse_args(argv)

    credentials = None
    if args.send:
        try:
            credentials = read_credentials(sys.stdin)
        except ValueError as error:
            print(f"FAILED: {error}")
            return 2

    # Late imports: the app modules read the database settings at import time.
    from backend.live_price_fetch import run_manual_price_fetch
    from backend.portfolio_signals import load_signals
    from utils.daily_report import build_report, report_rows

    failed: list = []
    if not args.no_fetch:
        result = run_manual_price_fetch()
        failed = result["failed"]
        print(f"Prices: {result['success']} of {result['total']} tickers"
              f"{' (failed: ' + ', '.join(failed) + ')' if failed else ''}; "
              f"USD->CAD {'ok' if result['fx_fetched'] else 'not fetched'}; "
              f"EPS for {len(result['eps_fetched'])} stock(s)"
              f"{' (none for: ' + ', '.join(result['eps_failed']) + ')' if result['eps_failed'] else ''}.")
        from jobs.get_market_data import update_rates
        print(update_rates())
    data = load_signals()
    rows = report_rows(data["signals"], data["allocation"])
    report = build_report(rows, date.today(), failed)
    if report is None and args.test_email:
        report = {"subject": "Portfolio: test e-mail (no buy signal today)",
                  "text": "The daily report e-mail works. No buy signal today.",
                  "html": "<p>The daily report e-mail works. No buy signal today.</p>"}
    if report is None:
        print("No buy signal today: no e-mail.")
        return 0
    if credentials is None:
        print(f"Subject: {report['subject']}\n\n{report['text']}")
        return 0
    if not deliver(make_message(report, credentials[0]), *credentials):
        return 1
    print(f"E-mail sent: {report['subject']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
