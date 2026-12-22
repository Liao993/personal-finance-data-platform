"""Admin > Categories & accounts: renaming or deleting a list item keeps saved
records consistent (they follow the rename, or move before a delete)."""
import pytest

from backend import settings_backend as sb


class FakeCursor:
    """Answers count(*) with `used` and SELECT 1 with a row."""

    def __init__(self, used=0):
        self.executed = []
        self.rowcount = 1
        self.used = used
        self._last = None

    def execute(self, sql, params=None):
        self.executed.append((sql, params))
        self._last = sql

    def fetchone(self):
        if "count(*)" in self._last and "transfer_to_account = %s)" in self._last:
            return (0,)
        if "count(*)" in self._last:
            return (self.used,)
        return (1,)


def test_rename_category_updates_expenses_and_store_rules():
    cursor = FakeCursor()
    counts = sb.rename_item(cursor, "expense_categories", {"id": 3, "name": "Car"}, "Cars")
    sqls = [sql for sql, _ in cursor.executed]
    # Counted first, then one list update: the foreign keys rename the records.
    assert "SELECT count(*) FROM expense WHERE category = %s" in sqls
    assert "SELECT count(*) FROM store_group_rules WHERE category = %s" in sqls
    assert sqls[-1] == "UPDATE expense_categories SET name = %s WHERE id = %s AND name = %s"
    assert cursor.executed[-1][1] == ["Cars", 3, "Car"]
    assert set(counts) == {"expense.category", "merchant_rules.category",
                           "store_group_rules.category"}


def test_rename_account_updates_every_account_column():
    cursor = FakeCursor()
    counts = sb.rename_item(cursor, "accounts", {"id": 1, "name": "Old Bank"}, "New Bank")
    assert set(counts) == {"transactions.account_name", "transactions.transfer_to_account",
                           "income.deposit_account", "portfolio_holdings.account_name"}


def test_store_rename_changes_no_records():
    cursor = FakeCursor()
    assert sb.rename_item(cursor, "common_stores", {"id": 1, "name": "Shop"}, "Shop 2") == {}
    assert len(cursor.executed) == 1


@pytest.mark.parametrize("table,row", [
    ("expense_categories", {"id": 1, "name": "Traveling"}),
    ("expense_categories", {"id": 2, "name": "House", "is_system": True}),
])
def test_names_the_code_uses_are_locked(table, row):
    with pytest.raises(ValueError, match="cannot be renamed"):
        sb.rename_item(FakeCursor(), table, row, "Something")
    with pytest.raises(ValueError, match="cannot be deleted"):
        sb.delete_item(FakeCursor(), table, row)


def test_unused_item_is_deleted():
    cursor = FakeCursor(used=0)
    assert sb.delete_item(cursor, "payment_methods", {"id": 4, "name": "Old Card"}) == {}
    assert cursor.executed[-1] == (
        "DELETE FROM payment_methods WHERE id = %s AND name = %s", [4, "Old Card"])


def test_used_item_needs_a_target():
    cursor = FakeCursor(used=5)
    with pytest.raises(ValueError, match="used by 15 saved"):
        sb.delete_item(cursor, "expense_categories", {"id": 3, "name": "Car"})
    assert not any(sql.startswith(("UPDATE", "DELETE")) for sql, _ in cursor.executed)


def test_used_item_moves_records_then_is_deleted():
    cursor = FakeCursor(used=5)
    sb.delete_item(cursor, "expense_categories", {"id": 3, "name": "Car"}, move_to="Cars")
    sqls = [sql for sql, _ in cursor.executed]
    update = sqls.index("UPDATE expense SET category = %s WHERE category = %s")
    assert cursor.executed[update][1] == ["Cars", "Car"]
    delete = next(i for i, sql in enumerate(sqls) if sql.startswith("DELETE FROM expense_categories"))
    assert update < delete
    # The kept category takes over the chart key of the deleted one.
    assert sqls[-1].startswith("UPDATE expense_categories SET chart_key")


def test_flagged_account_and_picked_fund_cannot_be_deleted():
    with pytest.raises(ValueError, match="default spending"):
        sb.delete_item(FakeCursor(), "accounts",
                       {"id": 1, "name": "Main", "is_default_spending": True})
    with pytest.raises(ValueError, match="cover fund"):
        sb.delete_item(FakeCursor(), "fund_categories",
                       {"id": 1, "name": "Rainy Day", "is_cover_fund": True})


def test_rename_income_source_updates_income_and_linked_deposit_notes():
    cursor = FakeCursor(used=2)
    counts = sb.rename_item(cursor, "income_sources", {"id": 4, "name": "Side Hustle"}, "Freelance")
    sqls = [sql for sql, _ in cursor.executed]
    rename = "UPDATE income_sources SET name = %s WHERE id = %s AND name = %s"
    # The guard is lifted and the income sync trigger paused around the list
    # update, which renames the income rows through the foreign key.
    assert sqls.index("SELECT set_config('app.linked_edit', 'on', true)") \
        < sqls.index("ALTER TABLE income DISABLE TRIGGER income_transaction_sync_trigger") \
        < sqls.index(rename) \
        < sqls.index("ALTER TABLE income ENABLE TRIGGER income_transaction_sync_trigger")
    notes = [(sql, p) for sql, p in cursor.executed if "income_deposit_notes" in sql]
    assert len(notes) == 1 and notes[0][1] == ["Freelance"]
    assert counts == {"income.source": 2}


def test_delete_used_income_source_moves_income_rows():
    cursor = FakeCursor(used=3)
    counts = sb.delete_item(cursor, "income_sources", {"id": 4, "name": "Side Hustle"}, "Other")
    assert "income.source" in counts
    assert any(sql.startswith("DELETE FROM income_sources") for sql, _ in cursor.executed)


def test_income_source_investment_flag_is_editable():
    original = [{"id": 1, "name": "Dividend", "sort_order": 1000, "is_active": True,
                 "is_investment": False}]
    edited = [{**original[0], "is_investment": True}]
    assert sb.find_changes("income_sources", original, edited) == [
        {"id": 1, "name": "Dividend", "is_investment": True}
    ]
