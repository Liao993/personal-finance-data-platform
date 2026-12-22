"""Admin page Mortgage & income tab: money stays Decimal and bad values are refused."""
from decimal import Decimal

import pytest

from backend import money_settings_backend as mb

CURRENT = {
    "biweekly_income": Decimal("2000.00"),
    "mortgage_total": Decimal("300000.00"),
    "mortgage_left": Decimal("250000.00"),
}


def _form(**overrides):
    form = {key: float(value) if isinstance(value, Decimal) else value
            for key, value in CURRENT.items()}
    form.update(overrides)
    return form


def test_float_inputs_become_exact_decimals():
    assert mb.to_money(0.1, "x") == Decimal("0.10")
    assert mb.to_money(1999.995, "x") == Decimal("2000.00")
    assert isinstance(mb.clean_settings(_form())["mortgage_left"], Decimal)


def test_unchanged_form_saves_nothing():
    assert mb.changed_settings(CURRENT, mb.clean_settings(_form())) == {}


def test_only_changed_values_are_saved():
    cleaned = mb.clean_settings(_form(mortgage_left=249000.5))
    assert mb.changed_settings(CURRENT, cleaned) == {
        "mortgage_left": Decimal("249000.50"),
    }


def test_mortgage_left_cannot_exceed_total():
    with pytest.raises(ValueError, match="cannot be more"):
        mb.clean_settings(_form(mortgage_left=400000))


def test_negative_amount_is_refused():
    with pytest.raises(ValueError, match="negative"):
        mb.clean_settings(_form(biweekly_income=-1))


class FakeCursor:
    def __init__(self):
        self.executed = []

    def execute(self, sql, params=None):
        self.executed.append((sql, params))


def test_save_settings_uses_parameters():
    cursor = FakeCursor()
    mb.save_settings(cursor, {"mortgage_left": Decimal("1.00")})
    assert cursor.executed[0] == (
        "UPDATE app_settings SET amount = %s, updated_at = now() WHERE key = %s",
        [Decimal("1.00"), "mortgage_left"],
    )
    with pytest.raises(ValueError, match="Unknown setting"):
        mb.save_settings(cursor, {"evil": 1})


YEARS = [{"year": 2024, "principal": Decimal("6000.00"), "interest": Decimal("9600.00")}]


def test_new_and_changed_years_are_upserted():
    edited = [
        {"year": 2024, "principal": 6000.0, "interest": 9600.0},
        {"year": 2025.0, "principal": 6500.25, "interest": 9100.0},
        {"year": None, "principal": None, "interest": None},  # empty new line
        {"year": float("nan"), "principal": float("nan"), "interest": float("nan")},
        {"year": 2026, "principal": 100, "interest": float("nan")},  # blank = 0
    ]
    assert mb.clean_mortgage_years(YEARS, edited) == [
        {"year": 2025, "principal": Decimal("6500.25"), "interest": Decimal("9100.00")},
        {"year": 2026, "principal": Decimal("100.00"), "interest": Decimal("0.00")},
    ]


def test_years_cannot_be_removed_or_doubled():
    with pytest.raises(ValueError, match="cannot be removed"):
        mb.clean_mortgage_years(YEARS, [])
    with pytest.raises(ValueError, match="twice"):
        mb.clean_mortgage_years(YEARS, [
            {"year": 2024, "principal": 1, "interest": 1},
            {"year": 2024, "principal": 2, "interest": 2},
        ])
    with pytest.raises(ValueError, match="needs a year"):
        mb.clean_mortgage_years([], [{"year": None, "principal": 5, "interest": 0}])
