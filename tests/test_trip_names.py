"""Trip names Place-MMYYYY decide a trip's year and order, not expense dates."""
from datetime import date

import pandas as pd

from modules.traveling_stats.middle_layer.trip_summary import trips_by_year
from utils.trip_names import parse_trip, sort_trips_latest_first, trip_month, trip_name_warning


def test_parse_trip():
    assert parse_trip("Vancouver-102026") == ("Vancouver", 10, 2026)
    assert parse_trip("New York-012025") == ("New York", 1, 2025)
    assert parse_trip(" Ottawa-042024 ") == ("Ottawa", 4, 2024)
    for bad in ("Vancouver-Jan25", "Vancouver-132026", "Vancouver102026", "-102026",
                "Lake Cabin Trip", "", None):
        assert parse_trip(bad) is None, bad


def test_warning_only_for_bad_names():
    assert trip_name_warning("Vancouver-102026") is None
    assert trip_name_warning("") is None
    assert "Place-MMYYYY" in trip_name_warning("Vancouver-Jan25")


def test_trip_month_falls_back_to_a_date():
    assert trip_month("Montreal-122025", date(2026, 1, 3)) == date(2025, 12, 1)
    assert trip_month("Old trip", date(2024, 4, 17)) == date(2024, 4, 1)
    assert trip_month("Old trip") is None


def test_sort_by_name_month_not_expense_dates():
    trips = ["Seattle-102024", "Montreal-122025", "Muskoka-062025", "Old trip"]
    # Montreal's last expense is in January 2026; the old trip has no month in its name.
    last = {"Montreal-122025": date(2026, 1, 3), "Old trip": date(2025, 8, 1)}
    assert sort_trips_latest_first(trips, last) == [
        "Montreal-122025", "Old trip", "Muskoka-062025", "Seattle-102024"]


def test_year_comes_from_the_trip_name():
    """A Christmas trip into January with a hotel paid in June stays in 2025."""
    trips = pd.DataFrame({
        "trip": ["Montreal-122025", "Muskoka-062025", "Seattle-102024"],
        "first_day": pd.to_datetime(["2025-06-20", "2025-06-12", "2024-10-14"]),
        "last_day": pd.to_datetime(["2026-01-03", "2025-06-15", "2024-10-17"]),
    })
    assert trips_by_year(trips) == {2025: ["Montreal-122025", "Muskoka-062025"],
                                    2024: ["Seattle-102024"]}
