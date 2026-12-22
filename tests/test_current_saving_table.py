"""Current Saving Status table: funds are rows (Display order), accounts are columns."""
import pandas as pd

from modules.current_saving.component import Pivot_Table as pt


from utils.funds import FundSetting

SETTINGS = [
    FundSetting("Emergency", "emergency", display_order=10),
    FundSetting("Travel", "short_term", display_order=20),
    FundSetting("Retirement", "long_term", display_order=30),
    FundSetting("Empty Fund", "other", display_order=40),
    FundSetting("House", "house", display_order=80),
    FundSetting("Loans out", "loans", display_order=5),
]


def test_funds_are_rows_in_display_order_accounts_are_columns(monkeypatch):
    monkeypatch.setattr(pt, "get_summary_accounts", lambda: [
        ("Brokerage Long Name", "Brokerage"), ("Main Chequing", "Chequing"),
        ("TFSA Growth", "TFSA Growth"), ("Zero Account", "Zero"),
    ])
    monkeypatch.setattr(pt, "get_default_spending_account", lambda: "Main Chequing")
    data = pd.DataFrame([
        {"account_name": "Main Chequing", "fund_category": "Emergency", "amount": 100},
        {"account_name": "Brokerage Long Name", "fund_category": "Emergency", "amount": 0},
        {"account_name": "TFSA Growth", "fund_category": "Retirement", "amount": 50},
        {"account_name": "Hidden Account", "fund_category": "Retirement", "amount": 999},
    ])
    table = pt.build_pivot_table(data, SETTINGS)
    # Accounts and funds with nothing in them are left out.
    assert list(table.columns) == ["Fund", "Chequing", "TFSA Growth", pt.OTHER_ACCOUNTS, "Total"]
    assert list(table["Fund"]) == ["Emergency", "Retirement", "Total"]
    totals = table.set_index("Fund")["Total"]
    assert totals["Retirement"] == 1049 and totals["Total"] == 1149


def test_loans_shows_below_the_savings_total_house_is_left_out(monkeypatch):
    # House is not shown here at all: its deposits go to the default spending
    # account, so it has no balance of its own to display (2026-12-13).
    monkeypatch.setattr(pt, "get_summary_accounts", lambda: [("Main Chequing", "Chequing")])
    monkeypatch.setattr(pt, "get_default_spending_account", lambda: "Main Chequing")
    data = pd.DataFrame([
        {"account_name": "Main Chequing", "fund_category": "Travel", "amount": 100},
        {"account_name": "Main Chequing", "fund_category": "House", "amount": 90000},
        {"account_name": "Main Chequing", "fund_category": "Loans out", "amount": 500},
    ])
    table = pt.build_pivot_table(data, SETTINGS).set_index("Fund")
    assert list(table.index) == ["Travel", "Total", "Loans out (owed to you)"]
    assert table.loc["Total", "Total"] == 100


def test_loans_out_is_last(monkeypatch):
    monkeypatch.setattr(pt, "get_summary_accounts", lambda: [("Main Chequing", "Chequing")])
    monkeypatch.setattr(pt, "get_default_spending_account", lambda: "Main Chequing")
    data = pd.DataFrame([
        {"account_name": "Main Chequing", "fund_category": "House", "amount": 1},
        {"account_name": "Main Chequing", "fund_category": "Loans out", "amount": 1},
    ])
    labels = list(pt.build_pivot_table(data, SETTINGS)["Fund"])
    assert labels[-1].startswith("Loans out")


def test_hidden_account_column_is_left_out_when_empty(monkeypatch):
    monkeypatch.setattr(pt, "get_summary_accounts", lambda: [("Main Chequing", "Chequing")])
    monkeypatch.setattr(pt, "get_default_spending_account", lambda: "Main Chequing")
    data = pd.DataFrame([
        {"account_name": "Main Chequing", "fund_category": "Travel", "amount": 100},
        {"account_name": "Old Card", "fund_category": "Travel", "amount": 50},
        {"account_name": "Old Card", "fund_category": "Travel", "amount": -50},
    ])
    table = pt.build_pivot_table(data, SETTINGS)
    assert list(table.columns) == ["Fund", "Chequing", "Total"]


def test_lists_put_others_last():
    import utils.reference_data as rd

    sql = []
    original = rd._fetch_names
    try:
        rd._fetch_names = lambda query: sql.append(query) or ()
        rd.get_fund_categories()
    finally:
        rd._fetch_names = original
    assert "ORDER BY lower(name) IN ('other', 'others'), lower(name)" in sql[0]


def test_float_amounts_add_up_to_exact_cents(monkeypatch):
    from decimal import Decimal
    monkeypatch.setattr(pt, "get_summary_accounts", lambda: [("Main Chequing", "Chequing")])
    monkeypatch.setattr(pt, "get_default_spending_account", lambda: "Main Chequing")
    data = pd.DataFrame([
        {"account_name": "Main Chequing", "fund_category": "Travel", "amount": 0.1},
        {"account_name": "Main Chequing", "fund_category": "Travel", "amount": 0.2},
        {"account_name": "Main Chequing", "fund_category": "Travel", "amount": Decimal("-0.30")},
        {"account_name": "Main Chequing", "fund_category": "Travel", "amount": Decimal("1000.00")},
    ])
    table = pt.build_pivot_table(data, SETTINGS).set_index("Fund")
    assert table.loc["Travel", "Chequing"] == Decimal("1000.00")
    assert pt.negative_cells(table.reset_index()) == []


def test_negative_cell_is_listed(monkeypatch):
    from decimal import Decimal
    monkeypatch.setattr(pt, "get_summary_accounts", lambda: [("Main Chequing", "Chequing")])
    monkeypatch.setattr(pt, "get_default_spending_account", lambda: "Main Chequing")
    data = pd.DataFrame([
        {"account_name": "Main Chequing", "fund_category": "Travel", "amount": Decimal("-0.01")},
        {"account_name": "Main Chequing", "fund_category": "Emergency", "amount": Decimal("50.00")},
    ])
    assert pt.negative_cells(pt.build_pivot_table(data, SETTINGS)) == ["Travel / Chequing: -0.01"]


def test_house_row_does_not_appear_at_all(monkeypatch):
    monkeypatch.setattr(pt, "get_summary_accounts", lambda: [("Main Chequing", "Chequing")])
    monkeypatch.setattr(pt, "get_default_spending_account", lambda: "Main Chequing")
    data = pd.DataFrame([
        {"account_name": "Main Chequing", "fund_category": "Travel", "amount": 10},
        {"account_name": "Main Chequing", "fund_category": "House", "amount": -500},
    ])
    table = pt.build_pivot_table(data, SETTINGS)
    assert "House" not in list(table["Fund"])
    assert pt.negative_cells(table) == []


def test_type_totals_group_by_fund_type_and_skip_house_and_loans():
    data = pd.DataFrame([
        {"account_name": "Main Chequing", "fund_category": "Emergency", "amount": 100},
        {"account_name": "Main Chequing", "fund_category": "Travel", "amount": 50},
        {"account_name": "Brokerage", "fund_category": "Retirement", "amount": 200},
        {"account_name": "Main Chequing", "fund_category": "House", "amount": 9000},
        {"account_name": "Main Chequing", "fund_category": "Loans out", "amount": 500},
        {"account_name": "Main Chequing", "fund_category": "Empty Fund", "amount": 0},
    ])
    totals = pt.type_totals(data, SETTINGS)
    assert list(totals) == ["emergency", "short_term", "long_term"]
    assert totals["emergency"] == 100 and totals["short_term"] == 50
    assert totals["long_term"] == 200
    assert "house" not in totals and "loans" not in totals and "other" not in totals
