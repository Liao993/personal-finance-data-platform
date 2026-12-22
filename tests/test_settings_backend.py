"""Admin page Lists tab: validation and the SQL it sends (fake cursor, no database)."""
import pytest

from backend import settings_backend as sb


class FakeCursor:
    def __init__(self, results=None):
        self.results = list(results or [])
        self.executed = []
        self.rowcount = 1

    def execute(self, sql, params=None):
        self.executed.append((sql, params))

    def fetchall(self):
        return self.results.pop(0)


def _rows():
    return [
        {"id": 1, "name": "Grocery", "sort_order": 10, "is_active": True,
         "is_system": False, "used_in": 5},
        {"id": 2, "name": "Gifts", "sort_order": 20, "is_active": True,
         "is_system": False, "used_in": 0},
        {"id": 3, "name": "House", "sort_order": 200, "is_active": True,
         "is_system": True, "used_in": 2},
    ]


def _edited(**changes_by_id):
    rows = [dict(row) for row in _rows()]
    for row in rows:
        row.update(changes_by_id.get(f"id{row['id']}", {}))
    return rows


def test_clean_name_trims_and_rejects_duplicates_case_insensitive():
    assert sb.clean_name("  Pet   Food ", ["Grocery"]) == "Pet Food"
    with pytest.raises(ValueError, match="already in the list"):
        sb.clean_name("grocery ", ["Grocery"])
    with pytest.raises(ValueError, match="Type a name"):
        sb.clean_name("   ", ["Grocery"])


def test_no_edits_means_no_changes():
    assert sb.find_changes("expense_categories", _rows(), _edited()) == []


def test_changes_only_include_changed_columns():
    changes = sb.find_changes(
        "expense_categories", _rows(),
        _edited(id2={"is_active": False, "sort_order": 5}),
    )
    assert changes == [{"id": 2, "name": "Gifts", "sort_order": 5, "is_active": False}]


def test_name_edits_are_ignored():
    edited = _edited(id1={"name": "Renamed"})
    assert sb.find_changes("expense_categories", _rows(), edited) == []


def test_import_only_category_cannot_be_hidden():
    with pytest.raises(ValueError, match="cannot be hidden"):
        sb.find_changes("expense_categories", _rows(), _edited(id3={"is_active": False}))


def test_at_least_one_item_stays_visible():
    edited = _edited(id1={"is_active": False}, id2={"is_active": False})
    with pytest.raises(ValueError, match="at least one"):
        sb.find_changes("expense_categories", _rows(), edited)


def test_bad_values_are_refused_before_saving():
    with pytest.raises(ValueError, match="whole number"):
        sb.find_changes("expense_categories", _rows(), _edited(id1={"sort_order": "x"}))


def test_statement_parser_must_be_known():
    rows = [{"id": 7, "name": "Card A", "sort_order": 10, "is_active": True,
             "statement_parser": None, "used_in": 0}]
    edited = [dict(rows[0], statement_parser="Bank_B")]
    assert sb.find_changes("payment_methods", rows, edited)[0]["statement_parser"] == "Bank_B"
    with pytest.raises(ValueError, match="Statement parser"):
        sb.find_changes("payment_methods", rows, [dict(rows[0], statement_parser="XYZ")])


def test_unknown_table_is_refused():
    with pytest.raises(ValueError, match="Unknown list"):
        sb.fetch_list(FakeCursor(), "expense; DROP TABLE expense")


def test_apply_changes_uses_parameters_and_only_allowed_columns():
    cursor = FakeCursor()
    sb.apply_changes(cursor, "fund_categories",
                     [{"id": 4, "name": "x", "is_active": False, "evil": "1"}])
    sql, params = cursor.executed[0]
    assert sql == "UPDATE fund_categories SET is_active = %s WHERE id = %s"
    assert params == [False, 4]


def test_add_item_fills_defaults():
    cursor = FakeCursor()
    sb.add_item(cursor, "expense_categories", "Pet Food", 175)
    sql, params = cursor.executed[0]
    assert sql.startswith("INSERT INTO expense_categories (name, sort_order, is_active)")
    assert params == ["Pet Food", 175, True]


def test_fetch_list_adds_usage_counts():
    cursor = FakeCursor([
        [(1, "Flight", 10, True), (2, "Hotel", 20, False)],
        [("Flight", 3)],
    ])
    rows = sb.fetch_list(cursor, "travel_categories")
    assert [row["used_in"] for row in rows] == [3, 0]
    assert all(row["is_system"] is False for row in rows)


# --- Accounts -----------------------------------------------------------
def _accounts():
    base = {"sort_order": 10, "is_active": True, "display_name": None,
            "account_type": None, "show_in_summary": True,
            "is_default_spending": False,
            "is_system": False, "used_in": 0}
    return [
        dict(base, id=1, name="Main Chequing", is_default_spending=True),
        dict(base, id=2, name="Home Reserve"),
        dict(base, id=3, name="Notice Savings"),
    ]


def _accounts_edited(**changes_by_id):
    rows = [dict(row) for row in _accounts()]
    for row in rows:
        row.update(changes_by_id.get(f"id{row['id']}", {}))
    return rows


def test_accounts_need_exactly_one_default_spending_account():
    with pytest.raises(ValueError, match="Tick one account"):
        sb.find_changes("accounts", _accounts(),
                        _accounts_edited(id1={"is_default_spending": False}))
    with pytest.raises(ValueError, match="Only one account"):
        sb.find_changes("accounts", _accounts(),
                        _accounts_edited(id3={"is_default_spending": True}))


def test_flagged_account_cannot_be_hidden():
    with pytest.raises(ValueError, match="must stay visible"):
        sb.find_changes("accounts", _accounts(), _accounts_edited(id1={"is_active": False}))


def test_moving_the_default_clears_the_old_one_first():
    changes = sb.find_changes(
        "accounts", _accounts(),
        _accounts_edited(id1={"is_default_spending": False},
                         id3={"is_default_spending": True, "account_type": "Cash"}),
    )
    # The new one comes first in the edited table order on purpose.
    cursor = FakeCursor()
    assert sb.apply_changes(cursor, "accounts", list(reversed(changes))) == 2
    sqls = [(sql, params) for sql, params in cursor.executed]
    assert sqls[0] == ("UPDATE accounts SET is_default_spending = %s WHERE id = %s", [False, 1])
    assert ("is_default_spending = %s" in sqls[1][0]) and sqls[1][1][-1] == 3


def test_account_label_and_type_are_cleaned():
    changes = sb.find_changes(
        "accounts", _accounts(),
        _accounts_edited(id3={"display_name": "  Savings  ", "account_type": "TFSA"}),
    )
    assert changes[0]["display_name"] == "Savings"
    with pytest.raises(ValueError, match="Account type"):
        sb.find_changes("accounts", _accounts(), _accounts_edited(id3={"account_type": "Crypto"}))


def test_new_account_never_takes_a_flag():
    cursor = FakeCursor()
    sb.add_item(cursor, "accounts", "New Bank", 50,
                {"account_type": "Cash", "is_default_spending": True})
    sql, params = cursor.executed[0]
    assert sql.startswith(
        "INSERT INTO accounts (name, sort_order, is_active, display_name, account_type, "
        "show_in_summary, is_default_spending, portfolio_cash)"
    )
    assert params == ["New Bank", 50, True, None, "Cash", True, False, False]


def test_account_cash_on_portfolio_is_a_plain_tick():
    changes = sb.find_changes("accounts", _accounts(),
                              _accounts_edited(id1={"portfolio_cash": True},
                                               id3={"portfolio_cash": True}))
    assert [c.get("portfolio_cash") for c in changes] == [True, True]


def test_only_one_asset_class_holds_account_cash():
    base = {"sort_order": 10, "is_active": True, "portfolio_cash": False,
            "is_system": False, "used_in": 0}
    rows = [dict(base, id=1, name="Global ETF"), dict(base, id=2, name="Cash")]
    edited = [dict(r, portfolio_cash=True) for r in rows]
    with pytest.raises(ValueError, match="Only one asset class"):
        sb.find_changes("asset_classes", rows, edited)
    one = [rows[0], dict(rows[1], portfolio_cash=True)]
    assert sb.find_changes("asset_classes", rows, one) == [
        {"id": 2, "name": "Cash", "portfolio_cash": True}]


def test_new_fund_is_an_investment_fund_unless_told():
    cursor = FakeCursor()
    sb.add_item(cursor, "fund_categories", "Kids", 0, {"fund_type": "other"})
    cursor_house = FakeCursor()
    sb.add_item(cursor_house, "fund_categories", "Cottage", 0,
                {"fund_type": "house", "is_investment_fund": False})
    for cur, expected in ((cursor, True), (cursor_house, False)):
        sql, params = cur.executed[0]
        columns = sql.split("(")[1].split(")")[0].split(", ")
        assert params[columns.index("is_investment_fund")] is expected


class _TransferCursor:
    """Two transfer pairs between Old Bank and Main Chequing (one with a
    transfer group id, one older without), then the balance checks."""
    def __init__(self, partner_rows):
        self.partner_rows = list(partner_rows)
        self.executed = []
        self.rowcount = 0
        self._result = []

    def execute(self, sql, params=None):
        self.executed.append((sql, params))
        if "transaction_type = 'Transfer Out'" in sql:
            self._result = [
                (5, "Main Chequing", "Old Bank", "2024-01-01", "House", -100, None),
                (9, "Old Bank", "Main Chequing", "2024-02-01", "House", -40, "g-1"),
            ]
        elif "transaction_type = 'Transfer In'" in sql:
            self._result = self.partner_rows.pop(0)
        elif sql.startswith("SELECT fund_category, sum(amount)"):
            self._result = [("House", 500)]
        elif sql.startswith("DELETE"):
            self.rowcount = len(params[0])
            self._result = []

    def fetchall(self):
        return self._result


def test_transfers_between_pairs_each_out_with_its_in():
    cursor = _TransferCursor([[(6,)], [(10,)]])
    assert sb.transfers_between(cursor, "Old Bank", "Main Chequing") == [(5, 6), (9, 10)]


def test_transfer_without_partner_is_never_half_deleted():
    cursor = _TransferCursor([[(6,)], []])
    with pytest.raises(ValueError, match="no matching Transfer In"):
        sb.transfers_between(cursor, "Old Bank", "Main Chequing")


def test_delete_transfers_checks_the_balance():
    cursor = _TransferCursor([])
    assert sb.delete_transfers(cursor, "Old Bank", "Main Chequing", [(5, 6), (9, 10)]) == 4
