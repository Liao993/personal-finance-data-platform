"""Download the Bank of Canada's public rates (2026-12-26).

    python -m jobs.get_market_data      (./prod.sh get-market-data)

One request to the Bank's open Valet API. It names four public series and a
start date; nothing about you, your money or your holdings is sent. Also run at
the end of the daily price job, where a failure never stops the report.
Source: Bank of Canada, https://www.bankofcanada.ca/terms/ (free to use, credit
the Bank).
"""
from __future__ import annotations

import datetime as dt
import sys
from decimal import Decimal, InvalidOperation

SERIES = {"V39079": "policy_rate", "V80691311": "prime_rate", "V41690973": "cpi", "FXUSDCAD": "usd_cad"}
URL = f"https://www.bankofcanada.ca/valet/observations/{','.join(SERIES)}/json"
DAYS = 800  # two years, so every rate has one from a year before


def parse(answer: dict) -> list[tuple[str, dt.date, Decimal]]:
    """(series, date, value) rows; a date has only the series published that day."""
    rows = []
    for day in answer["observations"]:
        for code, name in SERIES.items():
            value = (day.get(code) or {}).get("v")
            try:
                rows.append((name, dt.date.fromisoformat(day["d"]), Decimal(value)))
            except (InvalidOperation, TypeError, ValueError):
                continue  # nothing published
    return rows


def fetch(today: dt.date) -> list[tuple[str, dt.date, Decimal]]:
    import requests

    response = requests.get(URL, params={"start_date": str(today - dt.timedelta(days=DAYS))}, timeout=30)
    response.raise_for_status()
    return parse(response.json())


def save(rows: list[tuple[str, dt.date, Decimal]]) -> None:
    from psycopg2.extras import execute_values
    from utils.connection import get_db_connection

    conn = get_db_connection()
    if not conn:
        raise RuntimeError("Database connection failed.")
    try:
        with conn, conn.cursor() as cursor:
            execute_values(cursor, """INSERT INTO bank_of_canada_rates (series, date, value) VALUES %s
                                      ON CONFLICT (series, date) DO UPDATE SET value = EXCLUDED.value""", rows)
    finally:
        conn.close()


def update_rates() -> str:
    """Fetch and save; one line that says how it went. Never raises."""
    try:
        rows = fetch(dt.date.today())
        missing = set(SERIES.values()) - {name for name, _, _ in rows}
        if missing:
            return f"Bank of Canada: FAILED, nothing saved (no data for {', '.join(sorted(missing))})"
        save(rows)
    except Exception as error:  # noqa: BLE001 - extra data must never stop the price job
        return f"Bank of Canada: FAILED, the saved rates stay ({type(error).__name__}: {error})"
    return f"Bank of Canada: {len(rows)} rates saved, newest {max(day for _, day, _ in rows)}"


def main() -> int:
    line = update_rates()
    print(line)
    return 1 if "FAILED" in line else 0


if __name__ == "__main__":
    sys.exit(main())
