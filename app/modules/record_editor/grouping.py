"""Group the filtered Admin records by one or two fields (no SQL needed).

Works on the rows a tab already loaded, so the totals always match the list
on screen. Amounts stay Decimal, so sums are exact to the cent.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

import pandas as pd  # type: ignore

NO_GROUP = "(no grouping)"
EMPTY = "(none)"
YEAR, MONTH = "Year", "Month"


@dataclass(frozen=True)
class Grouping:
    """What a tab can group by: label -> column (Year and Month use date)."""
    fields: dict[str, str]
    id_column: str = "id"
    in_and_out: bool = False  # transactions: money in, money out and net
    split: bool = False       # expenses: a part can come from a second fund

    @property
    def money_columns(self) -> list[str]:
        return ["Money in", "Money out", "Net"] if self.in_and_out else ["Total", "Average"]


INCOME_GROUPS = Grouping({
    YEAR: "date", MONTH: "date", "Source": "source", "Payer": "payer",
    "Deposit account": "deposit_account", "Fund": "fund_category",
    "Regular income": "regular", "Excluded from monthly": "exclude_from_monthly",
})
TRANSACTION_GROUPS = Grouping({
    YEAR: "date", MONTH: "date", "Type": "transaction_type", "Account": "account_name",
    "Fund": "fund_category", "Transfer to account": "transfer_to_account",
    "Trip": "trip", "Fund-to-fund movement": "fund_transfer", "Notes": "source_notes",
}, id_column="transaction_id", in_and_out=True)
EXPENSE_GROUPS = Grouping({
    YEAR: "date", MONTH: "date", "Category": "category", "Items": "items",
    "Payment method": "payment_method", "Fund": "target_fund_category",
    "Trip": "trip", "Traveling category": "traveling_category", "Paid by": "paid_by",
    "Fund withdrawal": "exclude_from_monthly", "Notes": "source_notes",
}, split=True)


def _split_by_fund(df: pd.DataFrame) -> pd.DataFrame:
    """One row per fund: the secondary part moves to its own fund."""
    has_split = df["split_fund_category_1"].notna() & (df["split_amount_1"].fillna(0) > 0)
    second = df[has_split].copy()
    first = df.copy()
    first.loc[has_split, "amount"] = second["amount"] - second["split_amount_1"]
    second["amount"] = second["split_amount_1"]
    second["target_fund_category"] = second["split_fund_category_1"]
    return pd.concat([first, second], ignore_index=True)


def _labels(df: pd.DataFrame, field: str, column: str) -> pd.Series:
    """The group each row belongs to, as text."""
    if field in (YEAR, MONTH):
        text = pd.to_datetime(df[column]).dt.strftime("%Y" if field == YEAR else "%Y-%m")
        return text.fillna(EMPTY)

    def label(value) -> str:
        if value is None or pd.isna(value) or not str(value).strip():
            return EMPTY
        if pd.api.types.is_bool(value):
            return "Yes" if value else "No"
        return str(value).strip()

    return df[column].map(label).astype(object)


def _total(amounts: pd.Series) -> Decimal:
    return sum(amounts, Decimal("0.00"))


def group_rows(df: pd.DataFrame, by: list[str], grouping: Grouping) -> pd.DataFrame:
    """Records and totals per group. Years and months run newest first, other
    fields biggest amount first."""
    data = df.copy()
    data["amount"] = [Decimal(str(a)) if pd.notna(a) else Decimal("0") for a in data["amount"]]
    if grouping.split and "Fund" in by:
        data["split_amount_1"] = [Decimal(str(a)) if pd.notna(a) else Decimal("0")
                                  for a in data["split_amount_1"]]
        data = _split_by_fund(data)
    keys = pd.DataFrame({field: _labels(data, field, grouping.fields[field]) for field in by})
    keys["id"], keys["amount"] = data[grouping.id_column], data["amount"]

    grand_total = _total(keys["amount"])
    rows = []
    for names, part in keys.groupby(by, sort=False):
        total, records = _total(part["amount"]), part["id"].nunique()
        row = {**dict(zip(by, names)), "Records": records}
        if grouping.in_and_out:
            row["Money in"] = _total(a for a in part["amount"] if a > 0)
            row["Money out"] = _total(a for a in part["amount"] if a < 0)
            row["Net"] = total
        else:
            row["Total"] = total
            row["Average"] = (total / records).quantize(Decimal("0.01"))
            row["% of total"] = round(float(total / grand_total * 100), 2) if grand_total else None
        rows.append(row)

    # Size of a group = money moved, so a net near zero still ranks by activity.
    sizes = {field: keys["amount"].map(abs).groupby(keys[field]).agg(_total).to_dict()
             for field in by}
    pair_sizes = keys["amount"].map(abs).groupby([keys[f] for f in by]).agg(_total).to_dict()

    def order(row: dict) -> tuple:
        position = []
        for depth, field in enumerate(by):
            name = row[field]
            if field in (YEAR, MONTH):
                position.append((name == EMPTY, -int(name.replace("-", "")) if name != EMPTY else 0))
            else:
                size = sizes[field][name] if depth == 0 else pair_sizes[tuple(row[f] for f in by)]
                position.append((-size, name))
        return tuple(position)

    return pd.DataFrame(sorted(rows, key=order))
