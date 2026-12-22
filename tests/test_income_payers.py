"""Stage 2a: income payer (Source = what kind of money, Payer = who paid)."""
import datetime as dt

import pandas as pd
import pytest

from backend import settings_backend as sb
from backend.record_filters import income_query
from modules.historical import charts
from modules.historical.view_data import PAYER_NOT_SET, income_frame
from modules.income_input.income_form import NEW_PAYER, NOT_SET, payer_name
from modules.settings.payer_mapping import suggested
from utils.money_rules import MonthFacts
from utils.reference_data import get_income_payers


class Cursor:
    def __init__(self, found=True, rowcount=3):
        self.executed = []
        self.found = found
        self.rowcount = rowcount

    def execute(self, sql, params=None):
        self.executed.append((sql, params))

    def fetchone(self):
        return (1,) if self.found else None


def test_payer_list_comes_from_admin():
    assert get_income_payers() == ["Company A", "Bank A", "Broker A"]


@pytest.mark.parametrize("picked,typed,expected", [
    (NOT_SET, None, (None, False)),
    ("Bank A", None, ("Bank A", False)),
    (NEW_PAYER, "  youtube  ", ("youtube", True)),
    (NEW_PAYER, "bank  a", ("Bank A", False)),  # already in the list
    (NEW_PAYER, "   ", (None, False)),
])
def test_payer_name_from_form(picked, typed, expected):
    assert payer_name(picked, typed, ["Company A", "Bank A"]) == expected


def test_rename_payer_updates_income_rows():
    cursor = Cursor(rowcount=1)
    counts = sb.rename_item(cursor, "income_payers", {"id": 2, "name": "Youtube"}, "YouTube")
    sqls = [sql for sql, _ in cursor.executed]
    assert "SELECT count(*) FROM income WHERE payer = %s" in sqls
    assert sqls[-2] == "UPDATE income_payers SET name = %s WHERE id = %s AND name = %s"
    assert set(counts) == {"income.payer"}


def test_payers_have_no_defaults_any_more():
    assert sb.spec_for("income_payers").extra_columns == ()
    assert ("income_payers", "default_source") not in sb.NAME_COLUMNS["income_sources"]


def test_map_income_rows_changes_one_pair():
    cursor = Cursor()
    assert sb.map_income_rows(cursor, "Company A", None, "Salary", "Company A") == 3
    sql, params = cursor.executed[-1]
    assert sql.startswith("UPDATE income SET source = %s, payer = %s")
    assert "payer IS NOT DISTINCT FROM %s" in sql
    assert params == ["Salary", "Company A", "Company A", None]


def test_map_income_rows_refuses_unknown_names_and_no_ops():
    with pytest.raises(ValueError, match="not in the income source list"):
        sb.map_income_rows(Cursor(found=False), "X", None, "Nope", None)
    with pytest.raises(ValueError, match="already their source"):
        sb.map_income_rows(Cursor(), "Salary", "Company A", "Salary", "Company A")


def test_set_income_payer_on_many_rows():
    cursor = Cursor(rowcount=2)
    assert sb.set_income_payer(cursor, [5, 3, 5], "Bank A") == 2
    sql, params = cursor.executed[-1]
    assert "id = ANY(%s)" in sql and params == ["Bank A", [3, 5], "Bank A"]
    with pytest.raises(ValueError):
        sb.set_income_payer(Cursor(), [], "Bank A")


def test_mapping_suggests_the_payer_named_in_source():
    row = {"source": "Company A", "payer": None}
    assert suggested(row, ["Salary", "Other"], ["Company A"]) == ("Salary", "Company A")
    row = {"source": "Salary", "payer": "Company A"}
    assert suggested(row, ["Salary"], ["Company A"]) == ("Salary", "Company A")


def test_admin_income_filter_by_payer():
    sql, params = income_query({"payers": ["Bank A", "(none)"]})
    assert "i.payer = ANY(%s) OR i.payer IS NULL" in sql
    assert "i.payer," in sql and params == [["Bank A"]]


def test_historical_income_frame_has_payer():
    facts = MonthFacts(income=[
        (dt.date(2025, 1, 1), "Salary", False, True, 100, "Company A"),
        (dt.date(2025, 1, 1), "Salary", False, True, 50, "Company B"),
        (dt.date(2025, 2, 1), "Salary", False, True, 70, None),
        (dt.date(2025, 2, 1), "Dividend", True, False, 30),  # old 5-field row
    ])
    from modules.historical.view_data import select
    df = income_frame(facts, select(facts, "House", 2025, False))
    assert set(df["payer"]) == {"Company A", "Company B", PAYER_NOT_SET}
    by_payer = charts.income_chart(df[df["type"] != "x"], by="payer")
    assert {trace.name for trace in by_payer.data} == {"Company A", "Company B", PAYER_NOT_SET}
    by_source = charts.income_chart(df)
    assert {trace.name for trace in by_source.data} == {"Salary", "Dividend"}
    salary = next(t for t in by_source.data if t.name == "Salary")
    assert sorted(salary.y) == [70, 150]  # payers summed per bar


def test_income_chart_accepts_frame_without_order():
    df = pd.DataFrame({"label": ["Jan"], "source": ["Salary"], "payer": ["A"], "amount": [1.0]})
    assert len(charts.income_chart(df, by="payer").data) == 1
