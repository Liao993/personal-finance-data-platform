"""House Expenses page: records table views, yearly charts and edit wording."""
from datetime import date
from decimal import Decimal

import pandas as pd

from modules.house_expenses.components.charts import (
    TOTAL as CHART_TOTAL, spending_by_category, spending_by_type, year_totals, yearly_bars,
)
from modules.house_expenses.components.kpi import cost_totals, principal_by_year, true_house_cost
from modules.house_expenses.components.sheet_sync import describe_edit
from modules.house_expenses.middle_layer.records import (
    TOTAL, category_by_year, filter_rows, month_by_category, prepare,
)

ROWS = pd.DataFrame(
    [
        (date(2025, 1, 5), "Mortgage payment", Decimal("1500.00"), "Mortgage", "Mortgage", True),
        (date(2025, 1, 9), "Lump sum", Decimal("5000.00"), "Extra Mortgage", "Extra Mortgage", True),
        (date(2024, 3, 1), "Mortgage payment", Decimal("1400.00"), "Mortgage", "Mortgage", True),
        (date(2024, 3, 2), "Furnace fix", Decimal("240.10"), "Furnace Repair", "Repairs", True),
        (date(2024, 2, 2), "Curtains", Decimal("60.00"), None, "Other", False),
    ],
    columns=["date", "items", "amount", "house_category", "house_summary_category", "from_sheet"],
).assign(year=lambda d: [x.year for x in d["date"]])


def test_filters_combine_and_search_reads_item_and_category():
    data = prepare(ROWS)
    assert len(filter_rows(data)) == 5
    assert list(filter_rows(data, years=[2024], categories=["Mortgage"])["Amount"]) == [Decimal("1400.00")]
    assert list(filter_rows(data, search="REPAIR")["Item"]) == ["Furnace fix"]
    assert filter_rows(data, search="(none").iloc[0]["Item"] == "Curtains"


def test_views_add_up_to_the_same_total():
    data = prepare(ROWS)
    by_year, by_month = category_by_year(data), month_by_category(data)
    total = ROWS["amount"].sum()
    assert list(by_year.columns) == ["Category", "2025", "2024", TOTAL]
    assert by_year.iloc[-1][TOTAL] == total
    assert list(by_month["Month"]) == ["2025-01", "2024-03", "2024-02", TOTAL]
    assert by_month.iloc[-1][TOTAL] == total


def test_charts_leave_extra_mortgage_out_of_the_yearly_total():
    totals = year_totals(ROWS)
    assert totals[2025] == Decimal("1500.00")
    by_type, by_category = spending_by_type(ROWS), spending_by_category(ROWS)
    assert by_type.loc[CHART_TOTAL, 2025] == Decimal("1500.00")
    assert by_type.loc["Extra Mortgage", 2025] == Decimal("5000.00")
    assert list(by_category.index) == ["Mortgage", "Others"]
    assert by_category.loc["Others", 2024] == Decimal("300.10")
    assert len(yearly_bars(by_type, totals).data) == 2


def test_edit_is_described_in_plain_words():
    old = {"date": "2024-01-12", "items": "Insurance", "amount": "95.00", "house_category": "Insurance"}
    new = {**old, "amount": "120.00", "house_category": ""}
    assert describe_edit(old, new) == "Price: $95.00 → $120.00; Category: Insurance → (empty)"


def test_yearly_costs_add_up_to_all_years():
    years = [cost_totals(ROWS[ROWS["year"] == y]) for y in (2024, 2025)]
    everything = cost_totals(ROWS)
    assert {key: sum(y[key] for y in years) for key in everything} == everything
    assert years[0]["operating"] == Decimal("300.10")
    assert years[0]["maintenance"] + years[0]["repairs"] + years[0]["other"] == years[0]["operating"]
    assert years[1]["operating"] == 0  # Extra Mortgage is not a cost


def test_true_house_cost_of_a_year_needs_its_principal():
    costs = cost_totals(ROWS[ROWS["year"] == 2024])
    principals = principal_by_year([(2024, Decimal("400"), Decimal("900")), (2024, Decimal("100"), Decimal("0"))])
    assert true_house_cost(costs, principals.get(2024)) == Decimal("1200.10")
    assert true_house_cost(costs, None) is None
    assert true_house_cost({**costs, "mortgage": Decimal("0")}, None) == costs["cash_paid"]
