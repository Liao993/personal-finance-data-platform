"""Travel me vs others: decided by the fund each expense was withdrawn from."""
from decimal import Decimal

import pandas as pd

from backend.record_filters import expense_query
from modules.record_editor.expense_editor import build_trip_options
from modules.upload_pdf.pipeline.display import apply_travel_fund_default
from utils.travel_paid_by import (
    BOTH, ME, OTHERS, others_paid_sql, paid_by_label, split_paid_by,
)

TRAVEL = "Traveling Funds"


def test_travel_fund_withdrawal_is_me():
    assert split_paid_by("310.00", [(TRAVEL, "-310.00")], TRAVEL) == (Decimal("310.00"), Decimal("0"))


def test_other_fund_withdrawal_is_others():
    me, others = split_paid_by("750.00", [("Shared Trip Money", "-750.00")], TRAVEL)
    assert (me, others) == (Decimal("0.00"), Decimal("750.00"))


def test_no_withdrawal_is_me():
    """Old trips entered before fund links count as paid by me."""
    assert split_paid_by("45.00", [], TRAVEL) == (Decimal("45.00"), Decimal("0"))


def test_split_over_two_funds_is_part_me_part_others():
    me, others = split_paid_by(
        "240.00", [(TRAVEL, "-90.00"), ("Shared Trip Money", "-150.00")], TRAVEL)
    assert (me, others) == (Decimal("90.00"), Decimal("150.00"))


def test_others_never_more_than_the_expense():
    assert split_paid_by("50", [("Others", "-80")], TRAVEL) == (Decimal("0"), Decimal("50"))


def test_labels():
    assert paid_by_label(100, 0) == ME
    assert paid_by_label(0, 100) == OTHERS
    assert paid_by_label(90, 150) == BOTH
    assert paid_by_label(None, None) == ME


def test_sql_uses_linked_withdrawals_and_the_travel_fund_role():
    sql = others_paid_sql("e")
    assert "t.expense_id = e.id" in sql
    assert "t.transaction_type = 'Withdrawal'" in sql
    assert "IS DISTINCT FROM travel_fund_name()" in sql
    assert sql.startswith("LEAST(e.amount,")
    assert "%s" not in sql


def test_admin_expense_table_has_paid_by_and_no_traveler_counts():
    sql, params = expense_query({})
    assert "AS paid_by" in sql
    assert "number_of_trav" not in sql and "travlerers" not in sql
    # Notes, trip and fund come right after the amount and category.
    select = sql.split(" FROM expense e")[0]
    assert select.index("e.source_notes") < select.index("e.payment_method")
    assert select.index("e.trip") < select.index("e.traveling_category")
    assert select.index("e.target_fund_category") < select.index("e.payment_method")
    assert params == []


def test_editor_trip_list_keeps_latest_first_order():
    trips = ["Lake Cabin Trip", "West Coast Trip", "", None, "West Coast Trip", "BC Road Trip"]
    assert build_trip_options(trips) == [None, "Lake Cabin Trip", "West Coast Trip", "BC Road Trip"]
    assert build_trip_options(trips, "Old Trip")[-1] == "Old Trip"
    assert build_trip_options(trips, "BC Road Trip").count("BC Road Trip") == 1


def test_upload_traveling_rows_default_to_the_travel_fund():
    df = pd.DataFrame({
        "category": ["Traveling", "Traveling", "Grocery"],
        "target_fund_category": [None, "Shared Trip Money", None],
        "exclude_from_monthly": [False, True, False],
    })
    out = apply_travel_fund_default(df, TRAVEL)
    funds = out["target_fund_category"].tolist()
    assert funds[:2] == [TRAVEL, "Shared Trip Money"] and pd.isna(funds[2])
    assert out["exclude_from_monthly"].tolist() == [True, True, False]
    # The input frame is not changed.
    assert pd.isna(df["target_fund_category"].tolist()[0])



def _rows():
    return pd.DataFrame({
        "id": [1, 2, 3, 4],
        "amount": [750.0, 240.0, 160.0, 45.0],
        "traveling_category": ["Hotel", "Food", "Tickets", None],
        "paid_by_me": [0.0, 90.0, 160.0, 45.0],
        "paid_by_others": [750.0, 150.0, 0.0, 0.0],
        "trip": ["T"] * 4,
    })


def test_trip_kpis():
    from modules.traveling_stats.middle_layer.trip_summary import trip_kpis
    k = trip_kpis(_rows())
    assert (k["total"], k["me"], k["others"]) == (1195.0, 295.0, 900.0)
    assert round(k["me_pct"] + k["others_pct"], 6) == 100


def test_category_breakdown_biggest_first_with_pct_of_trip():
    from modules.traveling_stats.middle_layer.trip_summary import category_breakdown
    out = category_breakdown(_rows())
    assert out["traveling_category"].tolist() == ["Hotel", "Food", "Tickets", "Others"]
    food = out.set_index("traveling_category").loc["Food"]
    assert (food["me"], food["others"], food["total"]) == (90.0, 150.0, 240.0)
    assert round(out["pct_of_trip"].sum(), 6) == 100


def test_trips_by_year_latest_first():
    from modules.traveling_stats.middle_layer.trip_summary import trips_by_year
    trips = pd.DataFrame({
        "trip": ["A", "B", "C"],
        "first_day": pd.to_datetime(["2024-04-01", "2024-10-01", "2025-06-01"]),
        "last_day": pd.to_datetime(["2024-04-05", "2024-10-09", "2025-06-09"]),
    })
    assert trips_by_year(trips) == {2025: ["C"], 2024: ["B", "A"]}


def test_trip_table_paid_by():
    from modules.traveling_stats.middle_layer.trip_summary import trip_table
    assert trip_table(_rows())["paid_by"].tolist() == [OTHERS, BOTH, ME, ME]
