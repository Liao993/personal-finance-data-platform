"""Admin page Stores tab: common stores and store -> category rules."""
import pytest

from backend import settings_backend as sb

CATEGORIES = ["Grocery", "Food Outside", "Gas"]
RULES = [
    {"id": 1, "keyword": "SUPERSTORE", "category": "Grocery", "sort_order": 10, "is_active": True},
    {"id": 2, "keyword": "STARBUCKS", "category": "Food Outside", "sort_order": 20, "is_active": True},
]


class FakeCursor:
    def __init__(self):
        self.executed = []
        self.rowcount = 1

    def execute(self, sql, params=None):
        self.executed.append((sql, params))


def test_keyword_is_upper_case_and_unique():
    assert sb.clean_keyword("  costco  wholesale ", ["SUPERSTORE"]) == "COSTCO WHOLESALE"
    with pytest.raises(ValueError, match="already a rule"):
        sb.clean_keyword("superstore", ["SUPERSTORE"])
    with pytest.raises(ValueError, match="Type the store keyword"):
        sb.clean_keyword(" ", [])


def test_rule_changes_only_list_changed_columns():
    edited = [dict(r) for r in RULES]
    edited[1].update(category="Grocery", sort_order=5, keyword="IGNORED")
    assert sb.find_rule_changes(RULES, edited, CATEGORIES) == [
        {"id": 2, "keyword": "STARBUCKS", "category": "Grocery", "sort_order": 5}
    ]


def test_rule_category_must_exist():
    edited = [dict(r) for r in RULES]
    edited[0]["category"] = "Unknown"
    with pytest.raises(ValueError, match="not an expense category"):
        sb.find_rule_changes(RULES, edited, CATEGORIES)


def test_rule_sql_uses_parameters():
    cursor = FakeCursor()
    sb.add_category_rule(cursor, "COSTCO", "Grocery", CATEGORIES, 30)
    assert cursor.executed[0] == (
        "INSERT INTO merchant_rules (rule_type, keyword, category, sort_order) "
        "VALUES ('category', %s, %s, %s)",
        ["COSTCO", "Grocery", 30],
    )
    sb.apply_rule_changes(cursor, [{"id": 2, "keyword": "X", "is_active": False}])
    assert cursor.executed[1] == (
        "UPDATE merchant_rules SET is_active = %s WHERE id = %s AND rule_type = 'category'",
        [False, 2],
    )


def test_common_stores_use_the_list_rules():
    cursor = FakeCursor()
    sb.add_item(cursor, "common_stores", "Grocery Mart", 40)
    assert cursor.executed[0] == (
        "INSERT INTO common_stores (name, sort_order, is_active) VALUES (%s, %s, %s)",
        ["Grocery Mart", 40, True],
    )


def test_pdf_matching_ignores_spaces_in_the_keyword():
    from modules.upload_pdf.middle_layer.common_category import (
        categorize_description_with_common_stores as categorize,
    )

    rules = {"CORNER BAKERY": "Food Outside", "SUPERSTORE": "Grocery"}
    assert categorize("CORNER BAKERY VICTORIA BC", rules) == "Food Outside"
    assert categorize("cornerbakery #12", rules) == "Food Outside"
    assert categorize("REAL CDN SUPERSTORE", rules) == "Grocery"
    assert categorize("UNKNOWN SHOP", rules) is None


def test_longest_keyword_is_checked_first():
    import utils.reference_data as rd

    sql = []
    original = rd._fetch_rows
    try:
        rd._fetch_rows = lambda query: sql.append(query) or ()
        rd.get_merchant_category_rules()
    finally:
        rd._fetch_rows = original
    assert "ORDER BY length(keyword) DESC" in sql[0]


def test_table_without_order_column_saves_only_what_changed():
    from backend import settings_backend as sb

    original = [{"id": 1, "name": "Shop", "sort_order": 10, "is_active": True},
                {"id": 2, "name": "B", "sort_order": 20, "is_active": True}]
    edited = [{"id": 1, "name": "Shop", "is_active": False},
              {"id": 2, "name": "B", "is_active": True}]
    assert sb.find_changes("common_stores", original, edited) == [
        {"id": 1, "name": "Shop", "is_active": False}]
