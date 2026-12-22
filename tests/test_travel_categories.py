"""Stage 2b: travel categories named by where you paid; Hotel and Food can be
renamed (PDF upload leaves the travel category for the review table)."""
import pytest

from backend import settings_backend as sb
from modules.expense_input.components.expense_form import travel_options, NO_TRAVEL_CATEGORY


class Cursor:
    def __init__(self):
        self.executed = []
        self.rowcount = 1

    def execute(self, sql, params=None):
        self.executed.append((sql, params))

    def fetchone(self):
        return (1,)


def test_hotel_and_food_can_be_renamed_now():
    counts = sb.rename_item(Cursor(), "travel_categories", {"id": 3, "name": "Hotel"}, "Hotel / Stay")
    assert counts == {"expense.traveling_category": 1,
                      "store_group_rules.travel_category": 1}


def test_picker_puts_none_last():
    assert travel_options(["Dining", "Flight", "Others"]) == ["Dining", "Flight", "Others", None]
    assert NO_TRAVEL_CATEGORY == "(none)"
