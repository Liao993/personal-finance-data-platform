"""Compare trips tab: per-day costs, what "usual" means, and the charts' data."""
from datetime import date

import pandas as pd
import pytest

from modules.traveling_stats.middle_layer import trip_compare as tc

A = dict(trip="A-052025", trip_month=date(2025, 5, 1), trip_start=date(2025, 5, 10),
         trip_end=date(2025, 5, 13), trip_days=4)
B = dict(trip="B-082024", trip_month=date(2024, 8, 1), trip_start=date(2024, 8, 1),
         trip_end=date(2024, 8, 10), trip_days=10)
C = dict(trip="C-092024", trip_month=date(2024, 9, 1), trip_start=date(2024, 9, 1),
         trip_end=date(2024, 9, 2), trip_days=2)


def _row(trip, day, category, amount, mine=None, when="On the trip"):
    return {**trip, "expense_date": day, "items": "x", "travel_category": category,
            "paid_when": when, "amount": amount, "paid_by_me": amount if mine is None else mine}


@pytest.fixture
def raw():
    return pd.DataFrame([
        _row(A, date(2025, 3, 1), "Hotel", 400.0, when="Booked ahead"),
        _row(A, date(2025, 5, 10), "Food", 100.0, mine=40.0),
        _row(A, date(2025, 5, 13), "Food", 60.0),
        _row(B, date(2024, 8, 1), "Hotel", 500.0),
        _row(B, date(2024, 8, 10), "Food", 100.0),
        _row(C, date(2024, 9, 1), "Tickets", 120.0),
    ])


def test_overview_counts_mine_or_the_whole_trip(raw):
    whole = tc.trip_overview(tc.with_cost(raw, only_mine=False))
    mine = tc.trip_overview(tc.with_cost(raw, only_mine=True)).set_index("trip")
    assert whole["trip"].tolist() == ["A-052025", "C-092024", "B-082024"]
    first = whole.iloc[0]
    assert (first["total"], first["per_day"], first["booked_ahead"]) == (560.0, 140.0, 400.0)
    assert first["top_category"] == "Hotel"
    assert mine.loc["A-052025", "total"] == 500.0
    assert mine.loc["A-052025", "booked_ahead_pct"] == 80.0


def test_usual_weighs_trips_by_their_days(raw):
    overview = tc.trip_overview(tc.with_cost(raw, only_mine=False))
    assert tc.usual_per_day(overview, "A-052025") == 720.0 / 12
    assert tc.usual_per_day(overview[overview["trip"] == "A-052025"], "A-052025") is None


def test_per_day_by_category_adds_up_to_the_trip_per_day(raw):
    rows = tc.with_cost(raw, only_mine=False)
    table = tc.per_day_by_category(rows, "A-052025").set_index("category")
    assert table["this_trip"].sum() == 140.0
    assert table["usual"].sum() == pytest.approx(60.0)
    assert table.loc["Tickets", "this_trip"] == 0 and table.loc["Tickets", "usual"] == 10.0


def test_daily_has_every_day_and_leaves_out_bookings(raw):
    table = tc.daily_spending(tc.with_cost(raw, only_mine=False), "A-052025")
    assert table.sum(axis=1).tolist() == [100.0, 0.0, 0.0, 60.0]


def test_views_and_years(raw):
    rows = tc.with_cost(raw, only_mine=False)
    overview = tc.trip_overview(rows)
    assert tc.by_trip_and_category(rows, overview, "total").sum(axis=1).tolist() == [560.0, 120.0, 600.0]
    assert tc.by_trip_and_category(rows, overview, "per_day").loc["B-082024", "Hotel"] == 50.0
    assert tc.by_trip_and_category(rows, overview, "share").sum(axis=1).round(6).tolist() == [100.0] * 3
    years = tc.by_year(overview)
    assert years["year"].tolist() == [2025, 2024]
    assert years.loc[1, ["trips", "days", "total", "per_trip", "per_day"]].tolist() == [2, 12, 720.0, 360.0, 60.0]


def test_small_categories_become_others_whoever_paid(raw):
    extra = pd.DataFrame([_row(B, date(2024, 8, 2), f"Cat{i}", 10.0 + i, mine=0.0) for i in range(8)])
    data = pd.concat([raw, extra])
    whole, mine = tc.with_cost(data, False), tc.with_cost(data, True)
    assert whole["category"].tolist() == mine["category"].tolist()
    order = tc.category_order(whole)
    assert len(order) == tc.MAX_CATEGORIES + 1 and order[-1] == "Others"


def test_headline_names_the_driver(raw):
    rows = tc.with_cost(raw, only_mine=False)
    text = tc.headline(tc.trip_overview(rows), tc.per_day_by_category(rows, "A-052025"), "A-052025")
    assert "133% more per day" in text and "Hotel" in text


def test_a_single_trip_and_a_trip_others_paid_do_not_fail(raw):
    only = tc.with_cost(raw[raw["trip"] == "A-052025"].assign(paid_by_me=0.0), only_mine=True)
    overview = tc.trip_overview(only)
    categories = tc.per_day_by_category(only, "A-052025")
    assert overview.loc[0, "booked_ahead_pct"] == 0 and categories.empty
    assert tc.headline(overview, categories, "A-052025") == ""
    assert tc.by_trip_and_category(only, overview, "share").to_numpy().sum() == 0
