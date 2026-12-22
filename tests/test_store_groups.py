"""Stage 2c: card store groups (Admin rule list; the database applies it)."""
import pytest

from backend import settings_backend as sb


class Cursor:
    def __init__(self, row=None):
        self.executed = []
        self.rowcount = 1
        self.row = row

    def execute(self, sql, params=None):
        self.executed.append((sql, params))

    def fetchone(self):
        return self.row


@pytest.mark.parametrize("text,key", [
    ("Sobey's #123", "sobeys#123"),
    ("SOBEYS", "sobeys"),
    ("Petro-Canada", "petrocanada"),
    ("petro canada", "petrocanada"),
    ("No Frills", "nofrills"),
    (None, ""),
])
def test_store_key_matches_the_database_rule(text, key):
    assert sb.store_key(text) == key


def test_group_names():
    assert sb.clean_group_name("  Costco  ", ["Gas"]) == "Costco"
    with pytest.raises(ValueError, match="already a group"):
        sb.clean_group_name("gas", ["Gas"])
    with pytest.raises(ValueError, match="Everything else"):
        sb.clean_group_name("everything else", [])


def test_priorities_must_be_unique_and_can_swap():
    groups = [{"id": 1, "name": "Sobeys brand", "priority": 1, "is_active": True},
              {"id": 2, "name": "Loblaws brand", "priority": 2, "is_active": True}]
    with pytest.raises(ValueError, match="both have priority 1"):
        sb.find_group_changes(groups, [dict(groups[0]), dict(groups[1], priority=1)])
    changes = sb.find_group_changes(groups, [dict(groups[0], priority=2),
                                             dict(groups[1], priority=1)])
    cursor = Cursor()
    sb.apply_group_changes(cursor, changes)
    sqls = [sql for sql, _ in cursor.executed]
    # Both move out of the way before either takes its new number.
    assert sqls[:2] == ["UPDATE store_groups SET priority = -id WHERE id = %s"] * 2


@pytest.mark.parametrize("value", ["0", "1001", "1.5", "x"])
def test_bad_priority(value):
    groups = [{"id": 1, "name": "Gas", "priority": 3, "is_active": True}]
    with pytest.raises(ValueError, match="Priority"):
        sb.find_group_changes(groups, [dict(groups[0], priority=value)])


def test_rule_values():
    assert sb.clean_rule_value("keyword", "  FoodLand ") == "foodland"
    with pytest.raises(ValueError):
        sb.clean_rule_value("keyword", " ' - ")
    assert sb.clean_rule_value("category", "Grocery", ["Grocery"]) == "Grocery"
    with pytest.raises(ValueError, match="Pick a expense category|Pick a"):
        sb.clean_rule_value("category", "Nope", ["Grocery"])
    with pytest.raises(ValueError):
        sb.clean_rule_value("store", "x")


def test_add_rule_writes_one_kind_column():
    cursor = Cursor()
    sb.add_store_group_rule(cursor, 3, "travel_category", "Gas")
    assert cursor.executed[0] == (
        "INSERT INTO store_group_rules (group_id, travel_category) VALUES (%s, %s)", [3, "Gas"])


def test_match_uses_the_database_function():
    assert sb.match_store_group(Cursor(row=("Gas", 'store contains "esso"')),
                                "ESSO 12", None, None) == ("Gas", 'store contains "esso"')
    assert sb.match_store_group(Cursor(row=None), "Shop", None, None) == (sb.NO_GROUP, None)


def test_renaming_categories_follows_into_rules():
    assert ("store_group_rules", "category") in sb.NAME_COLUMNS["expense_categories"]
    assert ("store_group_rules", "travel_category") in sb.NAME_COLUMNS["travel_categories"]
