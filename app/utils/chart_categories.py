"""Expense categories the charts single out, looked up by chart key.

Historical Stats shows some categories on their own line or bar (Grocery,
Car, ...). Each of those rows in expense_categories has a fixed chart_key, so the code asks for a key and gets the category's current
name: renaming a category in Admin needs no code change.

If no category has the key (for example it was deleted), the name the app
used before keys existed is used; it then matches no record and the amount
falls under "Others".
"""
from __future__ import annotations

import psycopg2  # type: ignore

# Key -> name used before chart keys existed (and the fallback).
DEFAULT_NAMES = {
    "grocery": "Grocery",
    "food_outside": "Food Outside",
    "household_goods": "Household Goods",
    "cell_phone": "Cell Phone",
    "gas": "Gas",
    "donation": "Donation",
    "gifts": "Gifts",
    "exercise": "Exercise",
    "special_savings": "Special Savings",
    "transportation": "Transportation",
    "education": "Education",
    "car": "Car",
}
KEYS = tuple(DEFAULT_NAMES)


def names_from_rows(rows) -> dict[str, str]:
    """{key: current name} from (chart_key, name) rows, defaults for the rest."""
    names = dict(DEFAULT_NAMES)
    for key, name in rows:
        if key in names and name:
            names[key] = name
    return names


def get_chart_names() -> dict[str, str]:
    """{chart key: current category name}, cached with the pick-lists."""
    from utils import reference_data  # late import: reference_data imports streamlit

    try:
        rows = reference_data._fetch_rows(
            "SELECT chart_key, name FROM expense_categories WHERE chart_key IS NOT NULL"
        )
    except (RuntimeError, psycopg2.Error):
        rows = ()
    return names_from_rows(rows)


def by_key(*keys: str) -> list[str]:
    """Current names of the given keys, in that order."""
    names = get_chart_names()
    return [names[key] for key in keys]


def colors_by_name(colors_by_key: dict[str, str]) -> dict[str, str]:
    """Turn {key: colour} into {current name: colour}; other keys pass through."""
    names = get_chart_names()
    return {names.get(key, key): color for key, color in colors_by_key.items()}
