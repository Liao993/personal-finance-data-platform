"""Save notes for split months and the Monthly Saving check (no database)."""
from datetime import date, datetime
from decimal import Decimal as D

import pandas as pd

from backend.saving_check_backend import month_start
from modules.saving_feedback import describe_changes, month_gaps

OCT = date(2026, 10, 1)
TRAVEL = ("Traveling Funds", False)
MEDIUM = ("Medium-term Saving", False)
EMERGENCY_ADJ = ("Emergency Funds", True)


def test_month_start_accepts_the_date_types_pages_pass():
    assert month_start(date(2026, 10, 17)) == OCT
    assert month_start(datetime(2026, 10, 17, 9, 30)) == OCT
    assert month_start(pd.Timestamp("2026-10-17")) == OCT
    assert month_start("2026-10-17") == OCT


def test_travel_change_is_named_with_old_and_new_amounts():
    before = {OCT: {TRAVEL: D("420.00"), MEDIUM: D("200.00")}}
    after = {OCT: {TRAVEL: D("365.00"), MEDIUM: D("200.00")}}
    assert describe_changes(before, after) == [
        "October 2026 is already split: Traveling Funds $420.00 -> $365.00."
    ]


def test_cut_past_travel_lists_every_fund_and_the_adjustment():
    before = {OCT: {TRAVEL: D("50.00"), MEDIUM: D("20.00")}}
    after = {OCT: {TRAVEL: D("0.00"), MEDIUM: D("0.00"), EMERGENCY_ADJ: D("30.00")}}
    note = describe_changes(before, after)[0]
    assert "Traveling Funds $50.00 -> $0.00" in note
    assert "Medium-term Saving $20.00 -> $0.00" in note
    assert ("Emergency Funds adjustment withdrawal (from earlier savings) "
            "$0.00 -> $30.00") in note


def test_split_month_without_change_says_so():
    rows = {OCT: {TRAVEL: D("420.00")}}
    assert describe_changes(rows, rows) == [
        "October 2026 is already split. Its saving did not change "
        "(this row is not regular income or spending)."
    ]


def test_months_not_split_get_no_note():
    assert describe_changes({}, {}) == []


def test_month_check_lists_only_months_that_do_not_add_up():
    checks = [
        (date(2026, 9, 1), D("5000.00"), D("3000.00"), D("2000.00")),
        (OCT, D("5000.00"), D("3200.00"), D("2000.00")),
    ]
    assert month_gaps(checks) == [{
        "Month": "2026-10",
        "Income - regular spending": "$1,800.00",
        "Saving split": "$2,000.00",
        "Difference": "$200.00",
    }]


def test_month_check_ignores_split_rounding():
    checks = [(OCT, D("100.00"), D("40.00"), D("60.03"))]
    assert month_gaps(checks) == []
