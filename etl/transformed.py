import re
from decimal import Decimal, InvalidOperation

import pandas as pd

# The sheet's header is row 1, so the first record (index 0) is sheet row 2.
FIRST_SHEET_ROW = 2


class SheetValueError(ValueError):
    """A sheet row holds a date or amount that cannot be read."""


def _money(value) -> Decimal | None:
    """Sheet amount -> Decimal with 2 places; None if it cannot be read.

    Blank (or a lone dash) counts as 0. "$1,500.10", "1500 CAD" and "(50)" work.
    """
    text = re.sub(r"(?i)cad|ca(?=\$)|[$,\s]", "", str(value))
    if text in ("", "-"):
        return Decimal("0.00")
    if text.startswith("(") and text.endswith(")"):
        text = f"-{text[1:-1]}"
    try:
        amount = Decimal(text)
    except InvalidOperation:
        return None
    return amount.quantize(Decimal("0.01")) if amount.is_finite() else None


def _is_blank(series):
    return series.isna() | (series.astype(str).str.strip() == "")


def dated_rows(df_raw):
    """Rows without a date are blank lines or notes, not expenses."""
    return df_raw[~_is_blank(df_raw["Date"])]


def sheet_notes(df_raw):
    """Sheet rows the owner may want to look at (they do not stop the sync)."""
    undated = _is_blank(df_raw["Date"])
    has_amount = ~_is_blank(df_raw["Amount"])
    return {
        "no_date_rows": [int(i) + FIRST_SHEET_ROW for i in df_raw.index[undated & has_amount]],
        "no_amount_rows": [int(i) + FIRST_SHEET_ROW for i in df_raw.index[~undated & ~has_amount]],
    }


def transformation(df_raw):
    """Clean the sheet rows. Stops on an unreadable date or amount, so a typo in
    the sheet can never replace a good row in the database."""
    df_raw = dated_rows(df_raw)
    dates = pd.to_datetime(df_raw["Date"], errors="coerce")
    amounts = [_money(value) for value in df_raw["Amount"]]

    problems = []
    for index, raw_date, raw_amount, parsed, amount in zip(
        df_raw.index, df_raw["Date"], df_raw["Amount"], dates, amounts
    ):
        row = f"row {int(index) + FIRST_SHEET_ROW}"
        if pd.isna(parsed):
            problems.append(f"{row}: date '{raw_date}'")
        if amount is None:
            problems.append(f"{row}: amount '{raw_amount}'")
    if problems:
        shown = "; ".join(problems[:10])
        more = f"; and {len(problems) - 10} more" if len(problems) > 10 else ""
        raise SheetValueError(f"Fix these cells in the Google Sheet, then fetch again: {shown}{more}")

    df_clean = pd.DataFrame(index=df_raw.index)
    df_clean["date"] = dates.dt.date
    df_clean["items"] = df_raw["Item"].astype(str).str.strip().str[:255]
    df_clean["amount"] = amounts
    df_clean["house_category"] = df_raw["Category"].astype(str).str.strip().str[:255]
    return df_clean.reset_index(drop=True)
