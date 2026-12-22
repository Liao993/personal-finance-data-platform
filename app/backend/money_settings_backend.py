"""Read and change personal figures edited on the Admin page:
app_settings (biweekly income, mortgage total and left) and
mortgage_yearly (principal and interest paid per year).

Money is Decimal end to end (never float). Functions that write take a cursor;
the caller commits or rolls back, so one Save is one transaction.
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

AMOUNT_KEYS = ("biweekly_income", "mortgage_total", "mortgage_left")
MAX_AMOUNT = Decimal("9999999999.99")  # fits NUMERIC(14,2)
MAX_YEARLY = Decimal("9999999999.99")  # fits NUMERIC(12,2)
MIN_YEAR, MAX_YEAR = 1900, 2200
CENT = Decimal("0.01")


def to_money(value, label: str, maximum: Decimal = MAX_AMOUNT) -> Decimal:
    """Value from a form or table as Decimal with 2 decimals; ValueError when
    it is empty, negative or too large. Floats go through str() so 0.1 stays 0.10."""
    if value is None or (isinstance(value, float) and value != value):  # NaN
        raise ValueError(f"{label}: enter an amount (0 if none).")
    try:
        amount = Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        raise ValueError(f"{label}: '{value}' is not an amount.") from None
    if amount < 0:
        raise ValueError(f"{label} cannot be negative.")
    if amount > maximum:
        raise ValueError(f"{label} is too large.")
    return amount


# --- app_settings -------------------------------------------------------------

def fetch_settings(cursor) -> dict:
    """{'biweekly_income': Decimal, 'mortgage_total': ..., 'mortgage_left': ...}."""
    cursor.execute("SELECT key, amount FROM app_settings")
    values: dict = {key: Decimal("0") for key in AMOUNT_KEYS}
    for key, amount in cursor.fetchall():
        if key in AMOUNT_KEYS:
            values[key] = Decimal(amount) if amount is not None else Decimal("0")
    return values


def clean_settings(form: dict) -> dict:
    """Check the form values; returns cleaned values or raises ValueError."""
    labels = {
        "biweekly_income": "Biweekly income",
        "mortgage_total": "Mortgage total",
        "mortgage_left": "Mortgage left",
    }
    cleaned: dict = {key: to_money(form.get(key), labels[key]) for key in AMOUNT_KEYS}
    if cleaned["mortgage_left"] > cleaned["mortgage_total"]:
        raise ValueError("Mortgage left cannot be more than the mortgage total.")
    return cleaned


def changed_settings(current: dict, cleaned: dict) -> dict:
    return {key: value for key, value in cleaned.items() if current.get(key) != value}


def save_settings(cursor, changes: dict) -> int:
    """UPDATE each changed key (rows exist: the migration inserted them)."""
    for key, value in changes.items():
        if key in AMOUNT_KEYS:
            cursor.execute(
                "UPDATE app_settings SET amount = %s, updated_at = now() WHERE key = %s",
                [value, key],
            )
        else:
            raise ValueError(f"Unknown setting: {key}")
    return len(changes)


# --- mortgage_yearly ----------------------------------------------------------

def _blank(value) -> bool:
    """None or NaN (an empty cell in the table)."""
    return value is None or (isinstance(value, float) and value != value)


def fetch_mortgage_years(cursor) -> list[dict]:
    cursor.execute("SELECT year, principal, interest FROM mortgage_yearly ORDER BY year")
    return [
        {"year": int(year), "principal": Decimal(principal), "interest": Decimal(interest)}
        for year, principal, interest in cursor.fetchall()
    ]


def clean_mortgage_years(original: list[dict], edited: list[dict]) -> list[dict]:
    """Rows to upsert (new or changed years). Removing a year is refused: set
    it to 0 instead, which the house page already ignores."""
    before = {row["year"]: row for row in original}
    seen: set[int] = set()
    upserts: list[dict] = []
    for row in edited:
        raw_year = row.get("year")
        principal_raw = 0 if _blank(row.get("principal")) else row["principal"]
        interest_raw = 0 if _blank(row.get("interest")) else row["interest"]
        if _blank(raw_year):
            if not principal_raw and not interest_raw:
                continue  # empty new line
            raise ValueError("Every row needs a year.")
        try:
            year = int(raw_year)
        except (TypeError, ValueError):
            raise ValueError(f"'{raw_year}' is not a year.") from None
        if not MIN_YEAR <= year <= MAX_YEAR:
            raise ValueError(f"Year {year} is out of range.")
        if year in seen:
            raise ValueError(f"Year {year} is listed twice.")
        seen.add(year)
        principal = to_money(principal_raw, f"{year} principal", MAX_YEARLY)
        interest = to_money(interest_raw, f"{year} interest", MAX_YEARLY)
        old = before.get(year)
        if old is None or old["principal"] != principal or old["interest"] != interest:
            upserts.append({"year": year, "principal": principal, "interest": interest})
    missing = sorted(set(before) - seen)
    if missing:
        raise ValueError(
            f"Years cannot be removed ({', '.join(map(str, missing))}). "
            "Set the amounts to 0 instead."
        )
    return upserts


def save_mortgage_years(cursor, upserts: list[dict]) -> int:
    for row in upserts:
        cursor.execute(
            "INSERT INTO mortgage_yearly (year, principal, interest) VALUES (%s, %s, %s) "
            "ON CONFLICT (year) DO UPDATE SET principal = EXCLUDED.principal, "
            "interest = EXCLUDED.interest, updated_at = now()",
            [row["year"], row["principal"], row["interest"]],
        )
    return len(upserts)
