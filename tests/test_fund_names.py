"""Built-in funds are found by role (utils/funds.py), never by a typed name."""
import re
from decimal import Decimal
from pathlib import Path

import pytest

from backend import settings_backend as sb
from utils import funds

APP = Path(__file__).resolve().parents[1] / "app"
# "House" is also an expense category, so it is not checked here.
NAMES = [name for role, name in funds.DEFAULT_NAMES.items() if role != "house"]


def test_no_page_types_a_built_in_fund_name():
    pattern = re.compile("|".join(rf"""(["']){re.escape(n)}\1""" for n in NAMES))
    offenders = []
    for path in APP.rglob("*.py"):
        if path.name == "funds.py":
            continue
        for number, line in enumerate(path.read_text().splitlines(), 1):
            if pattern.search(line):
                offenders.append(f"{path.relative_to(APP)}:{number}")
    assert offenders == [], f"Use utils.funds.get_funds() instead: {offenders}"


def test_renamed_fund_is_used_everywhere():
    f = funds.funds_from_settings([
        funds.FundSetting("Long-term Nest Egg", "long_term", display_order=1),
        funds.FundSetting("Trips", "short_term", is_trip_fund=True),
    ])
    assert f.retirement == "Long-term Nest Egg"
    assert f.saving == ("Long-term Nest Egg", "Medium-term Saving", "Trips")
    assert f.emergency == "Emergency Funds"  # no cover fund ticked: old name


def test_get_funds_reads_types_and_pickers():
    f = funds.get_funds()
    assert f.retirement == "Retirement Saving"
    assert f.travel == "Traveling Funds"
    assert f.house == "House"


def test_first_fund_of_a_type_in_display_order_wins():
    f = funds.funds_from_settings([
        funds.FundSetting("B Medium", "medium_term", display_order=20),
        funds.FundSetting("A Medium", "medium_term", display_order=30),
        funds.FundSetting("Z Medium", "medium_term"),
    ])
    assert f.medium_term == "B Medium"


def test_loans_out_always_shows_last():
    names = funds.display_order_names([
        funds.FundSetting("Lent", "loans", display_order=1),
        funds.FundSetting("Trips", "short_term", display_order=5),
        funds.FundSetting("House", "house", display_order=9),
    ])
    assert names == ["Trips", "House", "Lent"]


def _funds():
    return [
        {"id": 1, "name": "Retirement Saving", "sort_order": 10, "is_active": True,
         "fund_type": "long_term", "saving_pct": Decimal("60"), "adjust_order": 2,
         "display_order": 40, "is_trip_fund": False,
         "is_cover_fund": False, "is_system": False, "used_in": 3},
        {"id": 2, "name": "Trips", "sort_order": 20, "is_active": True,
         "fund_type": "short_term", "saving_pct": Decimal("40"), "adjust_order": 1,
         "display_order": 20, "is_trip_fund": True,
         "is_cover_fund": False, "is_system": False, "used_in": 0},
        {"id": 3, "name": "House", "sort_order": 30, "is_active": True,
         "fund_type": "house", "saving_pct": Decimal("0"), "adjust_order": None,
         "display_order": 80, "is_trip_fund": False,
         "is_cover_fund": False, "is_system": False, "used_in": 0},
    ]


def test_an_adjust_order_number_belongs_to_one_fund_only():
    edited = [dict(r) for r in _funds()]
    edited[1]["adjust_order"] = 2
    with pytest.raises(ValueError, match="both have Adjust order 2"):
        sb.find_changes("fund_categories", _funds(), edited)


def test_a_picker_belongs_to_one_fund_only():
    edited = [dict(r) for r in _funds()]
    edited[0]["is_trip_fund"] = True
    with pytest.raises(ValueError, match="Only one fund can be the trip fund"):
        sb.find_changes("fund_categories", _funds(), edited)


def test_the_percent_must_add_up_to_100():
    edited = [dict(r) for r in _funds()]
    edited[0]["saving_pct"] = 50.5
    with pytest.raises(ValueError, match="add up to 90.50%"):
        sb.find_changes("fund_categories", _funds(), edited)


def test_all_percent_zero_is_allowed():
    edited = [dict(r) for r in _funds()]
    edited[0]["saving_pct"] = 0
    edited[1]["saving_pct"] = None
    changes = sb.find_changes("fund_categories", _funds(), edited)
    assert {c["id"]: c["saving_pct"] for c in changes} == {1: Decimal("0.00"), 2: Decimal("0.00")}


def test_house_gets_no_percent():
    edited = [dict(r) for r in _funds()]
    edited[0]["saving_pct"] = 50
    edited[2]["saving_pct"] = 10
    edited[2]["adjust_order"] = 3
    with pytest.raises(ValueError, match="gets no % of saving"):
        sb.find_changes("fund_categories", _funds(), edited)


def test_a_fund_with_a_percent_needs_an_adjust_order():
    edited = [dict(r) for r in _funds()]
    edited[0]["adjust_order"] = None
    with pytest.raises(ValueError, match="give it an Adjust order"):
        sb.find_changes("fund_categories", _funds(), edited)


def test_a_fund_with_a_percent_stays_visible():
    edited = [dict(r) for r in _funds()]
    edited[0]["is_active"] = False
    with pytest.raises(ValueError, match="must stay visible"):
        sb.find_changes("fund_categories", _funds(), edited)


def test_only_one_house_fund():
    edited = [dict(r) for r in _funds()]
    edited[0]["fund_type"] = "house"
    edited[0]["saving_pct"] = 0
    edited[1]["saving_pct"] = 100
    with pytest.raises(ValueError, match="Only one fund can have the type House"):
        sb.find_changes("fund_categories", _funds(), edited)


def test_unknown_type_is_refused():
    edited = [dict(r) for r in _funds()]
    edited[0]["fund_type"] = "rainy_day"
    with pytest.raises(ValueError, match="Type must be one of"):
        sb.find_changes("fund_categories", _funds(), edited)


def test_a_picked_or_percent_fund_cannot_be_deleted():
    rows = _funds()
    assert "trip fund" in sb.delete_blocker("fund_categories", rows[1])
    assert "% of monthly saving" in sb.delete_blocker("fund_categories", rows[0])
    other = dict(rows[0], saving_pct=Decimal("0"))
    assert sb.delete_blocker("fund_categories", other) is None


class FakeCursor:
    def __init__(self):
        self.executed = []
        self.rowcount = 1

    def execute(self, sql, params=None):
        self.executed.append((sql, params))

    def fetchone(self):
        return (1,)


def test_swapping_adjust_orders_clears_them_first():
    edited = [dict(r) for r in _funds()]
    edited[0]["adjust_order"] = 1
    edited[1]["adjust_order"] = 2
    changes = sb.find_changes("fund_categories", _funds(), edited)
    cursor = FakeCursor()
    sb.apply_changes(cursor, "fund_categories", changes)
    sql = "UPDATE fund_categories SET adjust_order = %s WHERE id = %s"
    assert cursor.executed[:2] == [(sql, [None, 1]), (sql, [None, 2])]
    assert cursor.executed[2:] == [(sql, [1, 1]), (sql, [2, 2])]


def test_moving_a_picker_clears_it_first():
    edited = [dict(r) for r in _funds()]
    edited[1]["is_trip_fund"] = False
    edited[0]["is_trip_fund"] = True
    changes = sb.find_changes("fund_categories", _funds(), edited)
    cursor = FakeCursor()
    sb.apply_changes(cursor, "fund_categories", changes)
    sql = "UPDATE fund_categories SET is_trip_fund = %s WHERE id = %s"
    assert cursor.executed[0] == (sql, [False, 2])
    assert (sql, [True, 1]) in cursor.executed[1:]


def test_rename_updates_every_fund_column_and_pauses_the_income_trigger():
    cursor = FakeCursor()
    counts = sb.rename_fund(cursor, 1, "Retirement Saving", "Nest Egg")
    sqls = [sql for sql, _ in cursor.executed]
    # The records follow through the foreign keys (ON UPDATE CASCADE); the
    # income sync trigger is paused around the list update that cascades.
    rename = "UPDATE fund_categories SET name = %s WHERE id = %s AND name = %s"
    i = sqls.index(rename)
    assert "DISABLE TRIGGER" in sqls[i - 1] and "ENABLE TRIGGER" in sqls[i + 1]
    assert "SELECT set_config('app.linked_edit', 'on', true)" in sqls[:i]
    assert not any(sql.startswith("UPDATE transactions SET fund_category") for sql in sqls)
    assert set(counts) == {"transactions.fund_category", "income.fund_category",
                           "expense.target_fund_category", "expense.split_fund_category_1",
                           "portfolio_holdings.fund_category"}
