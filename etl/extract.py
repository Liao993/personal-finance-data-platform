import os

import gspread
import pandas as pd

SHEET_COLUMNS = ["Date", "Item", "Amount", "Category"]


def extract(filepath):
    """Read the house-expense sheet into a DataFrame.

    Dev sets HOUSE_SHEET_CSV to a fake CSV so it never reads the real sheet.
    Prod reads the Google Sheet named by GOOGLE_SHEET_ID / GOOGLE_SHEET_NAME.
    """
    csv_path = os.getenv("HOUSE_SHEET_CSV")
    if csv_path:
        df_raw = pd.read_csv(csv_path, dtype=str, keep_default_na=False)
    else:
        gc = gspread.service_account(filename=filepath)
        sh = gc.open_by_key(os.getenv("GOOGLE_SHEET_ID"))
        worksheet = sh.worksheet(os.getenv("GOOGLE_SHEET_NAME"))
        df_raw = pd.DataFrame(worksheet.get_all_records())

    if df_raw.empty:
        return pd.DataFrame(columns=SHEET_COLUMNS)

    missing = [c for c in SHEET_COLUMNS if c not in df_raw.columns]
    if missing:
        raise ValueError(f"The house sheet is missing column(s): {', '.join(missing)}")
    return df_raw
