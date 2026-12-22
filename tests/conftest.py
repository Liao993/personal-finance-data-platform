"""Tests never touch a database: the pick-lists come from fixed fake lists."""
import sys
from decimal import Decimal
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

FAKE_LISTS = {
    "expense_categories": ["Grocery", "Food Outside", "Gas", "Traveling", "Others"],
    "travel_categories": ["Flight", "Hotel", "Food", "Others"],
    "payment_methods": ["Card A", "Card B", "Cash"],
    "accounts": ["Main Chequing", "Home Reserve", "Notice Savings", "TFSA Growth"],
    "fund_categories": ["Traveling Funds", "Retirement Saving", "House", "Others"],
    "income_sources": ["Salary", "Interest Earning", "Other"],
    "income_payers": ["Company A", "Bank A", "Broker A"],
    "asset_classes": ["Global ETF", "Bond ETF", "HISA / Cash ETF"],
}
FAKE_INVESTMENT_SOURCES = ("Interest Earning",)
FAKE_STORES = ["Grocery Mart", "Coffee Shop", "Home Insurance Co"]
FAKE_KEYWORDS = {
    "home_region": ("BC",),
    "hotel": ("AGODA", "BOOKING"),
    "not_travel": ("PHONECO",),
}
FAKE_CATEGORY_RULES = (("SUPERSTORE", "Grocery"), ("STARBUCKS", "Food Outside"))
FAKE_DEFAULT_SPENDING = "Main Chequing"
FAKE_FIRST_YEAR = 2023
FAKE_SETTINGS = (
    ("biweekly_income", Decimal("2000.00"), None),
    ("mortgage_total", Decimal("300000.00"), None),
    ("mortgage_left", Decimal("250000.00"), None),
)
FAKE_MORTGAGE_YEARS = ((2024, Decimal("8000.00"), Decimal("9000.00")),)


def fake_fetch_names(query: str):
    if "MIN(EXTRACT(YEAR" in query:
        return (FAKE_FIRST_YEAR,)
    if "is_default_spending" in query:
        return (FAKE_DEFAULT_SPENDING,)
    if "FROM income_sources WHERE is_investment" in query:
        return FAKE_INVESTMENT_SOURCES
    if "FROM common_stores" in query:
        return tuple(FAKE_STORES)
    for rule_type, keywords in FAKE_KEYWORDS.items():
        if f"rule_type = '{rule_type}'" in query:
            return keywords
    for table, names in FAKE_LISTS.items():
        if f"FROM {table}" in query:
            if table == "expense_categories" and "NOT is_system" not in query:
                return tuple(names + ["House"])
            return tuple(names)
    raise AssertionError(f"Unexpected reference query: {query}")


def fake_fetch_rows(query: str):
    if "fund_type, saving_pct" in query:
        # name, type, %, adjust order, display order, trip, cover, active
        return (
            ("Traveling Funds", "short_term", Decimal("15"), 1, 20, True, False, True),
            ("Retirement Saving", "long_term", Decimal("85"), 2, 40, False, False, True),
            ("House", "house", Decimal("0"), None, 80, False, False, True),
        )
    if "FROM expense_categories WHERE chart_key" in query:
        return (("car", "Cars"),)
    if "rule_type = 'category'" in query:
        return FAKE_CATEGORY_RULES
    if "FROM app_settings" in query:
        return FAKE_SETTINGS
    if "FROM mortgage_yearly" in query:
        return FAKE_MORTGAGE_YEARS
    if "show_in_summary" in query:
        return tuple((name, name) for name in FAKE_LISTS["accounts"])
    raise AssertionError(f"Unexpected reference query: {query}")


@pytest.fixture(autouse=True)
def reference_lists(monkeypatch):
    from utils import reference_data

    monkeypatch.setattr(reference_data, "_fetch_names", fake_fetch_names)
    monkeypatch.setattr(reference_data, "_fetch_rows", fake_fetch_rows)
