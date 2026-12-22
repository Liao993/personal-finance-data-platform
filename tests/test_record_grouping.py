"""Admin "Group by" totals (no database)."""
from datetime import date
from decimal import Decimal as D

import pandas as pd

from modules.record_editor.grouping import (
    EXPENSE_GROUPS, INCOME_GROUPS, TRANSACTION_GROUPS, group_rows,
)


def _expenses() -> pd.DataFrame:
    rows = [
        (1, date(2030, 1, 5), D("10.10"), "Groceries", None, None, D("0")),
        (2, date(2030, 1, 9), D("20.20"), "Groceries", None, None, D("0")),
        (3, date(2030, 2, 1), D("100.00"), "Car", "Medium", "Emergency", D("40.00")),
        (4, date(2030, 2, 2), D("5.00"), None, "Medium", None, None),
    ]
    return pd.DataFrame(rows, columns=["id", "date", "amount", "category",
                                       "target_fund_category", "split_fund_category_1",
                                       "split_amount_1"])


def test_group_by_category_is_exact_and_biggest_first():
    table = group_rows(_expenses(), ["Category"], EXPENSE_GROUPS)
    assert table["Category"].tolist() == ["Car", "Groceries", "(none)"]
    assert table["Total"].tolist() == [D("100.00"), D("30.30"), D("5.00")]
    assert table["Records"].tolist() == [1, 2, 1]
    assert table["Average"].tolist()[1] == D("15.15")
    assert abs(table["% of total"].sum() - 100) < 0.05


def test_fund_groups_share_a_split_expense():
    table = group_rows(_expenses(), ["Fund"], EXPENSE_GROUPS).set_index("Fund")
    assert table.loc["Medium", "Total"] == D("65.00")
    assert table.loc["Emergency", "Total"] == D("40.00")
    assert table["Total"].sum() == D("135.30")
    assert table.loc["Emergency", "Records"] == 1


def test_two_fields_months_newest_first():
    table = group_rows(_expenses(), ["Month", "Category"], EXPENSE_GROUPS)
    assert list(zip(table["Month"], table["Category"])) == [
        ("2030-02", "Car"), ("2030-02", "(none)"), ("2030-01", "Groceries")]


def test_transactions_show_in_out_and_net():
    df = pd.DataFrame({"transaction_id": [1, 2, 3], "date": [date(2030, 1, 1)] * 3,
                       "amount": [D("50.00"), D("-20.00"), D("5.00")],
                       "fund_category": ["A", "A", "B"], "fund_transfer": [True, False, False]})
    table = group_rows(df, ["Fund"], TRANSACTION_GROUPS)
    assert table.iloc[0].to_dict() == {"Fund": "A", "Records": 2, "Money in": D("50.00"),
                                       "Money out": D("-20.00"), "Net": D("30.00")}
    moves = group_rows(df, ["Fund-to-fund movement"], TRANSACTION_GROUPS)
    assert set(moves["Fund-to-fund movement"]) == {"Yes", "No"}


def test_income_total_of_zero_has_no_share():
    df = pd.DataFrame({"id": [1], "date": [date(2030, 1, 1)], "amount": [D("0")], "source": ["X"]})
    assert group_rows(df, ["Source"], INCOME_GROUPS)["% of total"].tolist() == [None]
