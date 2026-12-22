"""Period picker on Home (no database)."""
from datetime import date

from modules.home.period import ALL_YEARS, WHOLE_YEAR, period_range

YEARS = [2026, 2025, 2023]


def test_all_years_covers_first_to_last_year():
    assert period_range(ALL_YEARS, WHOLE_YEAR, YEARS) == (
        date(2023, 1, 1), date(2027, 1, 1), "all years")


def test_all_years_ignores_a_month_picked_before():
    assert period_range(ALL_YEARS, "March", YEARS)[:2] == (date(2023, 1, 1), date(2027, 1, 1))


def test_year_and_month():
    assert period_range(2026, WHOLE_YEAR, YEARS) == (date(2026, 1, 1), date(2027, 1, 1), "2026")
    assert period_range(2026, "December", YEARS) == (
        date(2026, 12, 1), date(2027, 1, 1), "December 2026")
