"""Filter and total the house rows for the records table (no Streamlit)."""
from __future__ import annotations

import pandas as pd  # type: ignore

TOTAL = "Total"
NO_CATEGORY = "(none)"


def prepare(rows: pd.DataFrame) -> pd.DataFrame:
    """The columns the table shows, newest first, with whole-number years."""
    data = pd.DataFrame({
        "Date": pd.to_datetime(rows["date"]),
        "Item": rows["items"],
        "Category": rows["house_category"].fillna(NO_CATEGORY).replace("", NO_CATEGORY),
        "Type": rows["house_summary_category"],
        "Amount": rows["amount"],
        "from_sheet": rows["from_sheet"],
    })
    data["Year"] = data["Date"].dt.year
    data["Month"] = data["Date"].dt.strftime("%Y-%m")
    return data.sort_values("Date", ascending=False, kind="stable").reset_index(drop=True)


def filter_rows(data: pd.DataFrame, years=(), categories=(), search: str = "") -> pd.DataFrame:
    """Empty years, categories or search mean no filter. Search reads the item
    and the category, ignoring upper/lower case."""
    keep = pd.Series(True, index=data.index)
    if years:
        keep &= data["Year"].isin(years)
    if categories:
        keep &= data["Category"].isin(categories)
    if search.strip():
        text = data["Item"].astype(str) + " " + data["Category"]
        keep &= text.str.contains(search.strip(), case=False, regex=False)
    return data[keep].reset_index(drop=True)


def category_by_year(data: pd.DataFrame) -> pd.DataFrame:
    """One row per category (biggest first), one column per year, plus totals."""
    table = data.pivot_table(index="Category", columns="Year", values="Amount", aggfunc="sum", fill_value=0)
    table = table[sorted(table.columns, reverse=True)]
    table.columns = [str(year) for year in table.columns]
    table[TOTAL] = table.sum(axis=1)
    table = table.sort_values(TOTAL, ascending=False)
    table.loc[TOTAL] = table.sum()
    return table.reset_index()


def month_by_category(data: pd.DataFrame) -> pd.DataFrame:
    """One row per month (newest first), one column per category, plus totals."""
    table = data.pivot_table(index="Month", columns="Category", values="Amount", aggfunc="sum", fill_value=0)
    table = table[table.sum().sort_values(ascending=False).index]
    table.columns.name = None
    table.insert(0, TOTAL, table.sum(axis=1))
    table = table.sort_index(ascending=False)
    table.loc[TOTAL] = table.sum()
    return table.reset_index()
