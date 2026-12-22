"""Admin filters build the right SQL (no database)."""
from datetime import date, timedelta

from backend.record_filters import LINK_KINDS, expense_query, income_query, transaction_query


def test_no_filters_means_no_where():
    for build in (income_query, transaction_query, expense_query):
        sql, params = build({})
        assert " WHERE " not in sql.split(" FROM ")[-1]
        assert params == []


def test_empty_values_are_ignored():
    sql, params = income_query({"source_contains": "  ", "deposit_accounts": [],
                                "regular": None, "amount_min": None, "id": None})
    assert params == []


def test_income_filters():
    sql, params = income_query({
        "date_from": date(2030, 1, 1), "date_to": date(2030, 12, 31), "id": 7,
        "source_contains": " Bonus ", "notes_contains": "tfsa", "regular": False,
        "deposit_accounts": ["Main Chequing", "(none)"], "exclude_from_monthly": True,
        "fund_categories": ["Retirement Saving"], "amount_min": 10, "amount_max": 500,
    })
    assert "i.date >= %s" in sql and "i.date <= %s" in sql
    assert "(i.deposit_account = ANY(%s) OR i.deposit_account IS NULL)" in sql
    assert "COALESCE(i.regular, FALSE) = %s" in sql
    assert "ABS(i.amount) >= %s" in sql
    assert params == [date(2030, 1, 1), date(2030, 12, 31), 7, "%Bonus%", "%tfsa%", False,
                      ["Main Chequing"], True, ["Retirement Saving"], 10, 500]


def test_transactions_include_linked_rows_and_filter_by_link():
    sql, _ = transaction_query({})
    assert "expense_id IS NULL AND" not in sql.split(" FROM ")[-1]
    assert "'Expense #' || t.expense_id" in sql
    sql, params = transaction_query({"linked_to": ["Expense (fund withdrawal)", "Not linked"]})
    assert f"(({LINK_KINDS['Expense (fund withdrawal)']}) OR ({LINK_KINDS['Not linked']}))" in sql
    assert params == []


def test_transaction_amount_is_absolute_and_movement_flag():
    sql, params = transaction_query({"amount_min": 50, "fund_movement": True,
                                     "transaction_types": ["Withdrawal"]})
    assert "ABS(t.amount) >= %s" in sql
    assert params == [["Withdrawal"], True, 50]


def test_expense_fund_filter_matches_primary_or_split():
    sql, params = expense_query({"fund_categories": ["Traveling Funds"], "fund_withdrawal": True,
                                 "categories": ["Traveling"], "trips": ["(none)"]})
    assert "(e.target_fund_category = ANY(%s) OR e.split_fund_category_1 = ANY(%s))" in sql
    assert "(e.trip IS NULL)" in sql
    assert params == [["Traveling"], True, ["Traveling Funds"], ["Traveling Funds"]]


def test_results_selection_out_of_range_is_ignored():
    """A row clicked in a longer list must not crash a shorter one (IndexError)."""
    from modules.record_editor.common import selected_position
    assert selected_position([], 5) is None
    assert selected_position([2], 5) == 2
    assert selected_position([7], 3) is None


def test_results_signature_changes_with_the_rows():
    import pandas as pd
    from modules.record_editor.common import results_signature
    a = pd.DataFrame({"id": [3, 2, 1]})
    assert results_signature(a, "id") == results_signature(a.copy(), "id")
    assert results_signature(a, "id") != results_signature(a.iloc[:2], "id")


def test_transaction_trip_none_also_finds_empty_trips():
    sql, params = transaction_query({"trips": ["Vancouver-102026", "(none)"]})
    assert "(NULLIF(t.trip, '') = ANY(%s) OR NULLIF(t.trip, '') IS NULL)" in sql
    assert params == [["Vancouver-102026"]]


def test_period_picker_year_all_dates_and_range():
    from modules.record_editor.common import ALL_DATES, DATE_RANGE, period_dates
    a, b = date(2030, 3, 1), date(2030, 4, 1)
    assert period_dates(2025, a, b) == {"date_from": date(2025, 1, 1),
                                         "date_to": date(2025, 12, 31)}
    assert period_dates(ALL_DATES, a, b) == {"date_from": None, "date_to": None}
    assert period_dates(DATE_RANGE, a, b) == {"date_from": a, "date_to": b}


def test_period_fills_editable_dates(monkeypatch):
    from modules.record_editor import common
    state = {"tab_period": 2024}
    monkeypatch.setattr(common.st, "session_state", state)
    common._fill_dates("tab", 90)
    assert (state["tab_from"], state["tab_to"]) == (date(2024, 1, 1), date(2024, 12, 31))
    state["tab_period"] = common.ALL_DATES
    common._fill_dates("tab", 90)
    assert state["tab_from"] is None and state["tab_to"] is None
    state["tab_period"] = common.DATE_RANGE
    common._fill_dates("tab", 90)
    assert state["tab_to"] - state["tab_from"] == timedelta(days=90)


def test_default_dates():
    from modules.record_editor.common import default_dates
    assert default_dates(30, date(2030, 3, 31)) == (date(2030, 3, 1), date(2030, 3, 31))


def test_default_sort_is_newest_first():
    sql, _ = income_query({})
    assert sql.endswith(" ORDER BY i.date DESC NULLS LAST, i.id DESC")
    sql, _ = transaction_query({})
    assert sql.endswith(" ORDER BY t.date DESC NULLS LAST, t.transaction_id DESC")
    sql, _ = expense_query({})
    assert sql.endswith(" ORDER BY e.date DESC NULLS LAST, e.id DESC")


def test_sort_by_picks_a_listed_column_and_keeps_ties_newest_first():
    sql, params = expense_query({"sort_by": "Category", "sort_desc": False})
    assert sql.endswith(" ORDER BY LOWER(e.category) ASC NULLS LAST, e.date DESC, e.id DESC")
    assert params == []
    sql, _ = transaction_query({"sort_by": "Amount", "sort_desc": True})
    assert sql.endswith(" ORDER BY ABS(t.amount) DESC NULLS LAST, t.date DESC, t.transaction_id DESC")
    sql, _ = income_query({"sort_by": "Date", "sort_desc": False})
    assert sql.endswith(" ORDER BY i.date ASC NULLS LAST, i.id DESC")


def test_unknown_sort_falls_back_to_date():
    sql, _ = income_query({"sort_by": "amount; DROP TABLE income"})
    assert "DROP" not in sql
    assert sql.endswith(" ORDER BY i.date DESC NULLS LAST, i.id DESC")


def test_every_tab_offers_the_planned_sorts():
    from backend.record_filters import EXPENSE_SORTS, INCOME_SORTS, TRANSACTION_SORTS
    for sorts in (INCOME_SORTS, TRANSACTION_SORTS, EXPENSE_SORTS):
        assert {"Date", "Amount", "Fund"} <= set(sorts)
    assert "Category" in EXPENSE_SORTS and "Source" in INCOME_SORTS


def test_order_labels_match_the_kind_of_sort():
    from modules.record_editor.common import order_labels
    assert order_labels("Date") == {"Newest first": True, "Oldest first": False}
    assert order_labels("Amount")["Smallest first"] is False
    assert list(order_labels("Fund")) == ["A to Z", "Z to A"]


def test_linked_rows_are_changed_through_their_source():
    from modules.record_editor.transaction_editor import EXPENSE, INCOME, linked_source_labels
    expense = linked_source_labels(EXPENSE, 12)
    assert expense["title"] == "expense #12"
    assert expense["delete"] == "Delete the expense and its withdrawals"
    income = linked_source_labels(INCOME, 7)
    assert income["edit"] == "Edit the income" and "deposit" in income["delete"]


def test_not_operators_keep_rows_with_an_empty_field():
    sql, params = expense_query({
        "items_contains": "coffee", "items_contains_op": "does not contain",
        "notes_contains": "Refund", "notes_contains_op": "is not",
        "categories": ["Groceries"], "categories_op": "is not",
        "trips": ["Vancouver-102026", "(none)"], "trips_op": "is not",
        "fund_categories": ["Traveling Funds"], "fund_categories_op": "is not",
        "amount_min": 10, "amount_max": 20, "amount_op": "not between",
    })
    assert "((e.items ILIKE %s) IS NOT TRUE)" in sql
    assert "((LOWER(TRIM(e.source_notes)) = LOWER(%s)) IS NOT TRUE)" in sql
    assert "(((e.category = ANY(%s))) IS NOT TRUE)" in sql
    assert "(((e.trip = ANY(%s) OR e.trip IS NULL)) IS NOT TRUE)" in sql
    assert ("(((e.target_fund_category = ANY(%s) OR e.split_fund_category_1 = ANY(%s))) "
            "IS NOT TRUE)") in sql
    assert "((ABS(e.amount) >= %s AND ABS(e.amount) <= %s) IS NOT TRUE)" in sql
    assert params == ["%coffee%", "Refund", ["Groceries"], ["Vancouver-102026"],
                      ["Traveling Funds"], ["Traveling Funds"], 10, 20]


def test_operator_without_a_value_is_no_filter():
    for build in (income_query, transaction_query, expense_query):
        _, params = build({"notes_contains": " ", "notes_contains_op": "is not",
                           "fund_categories": [], "fund_categories_op": "is not",
                           "amount_op": "not between"})
        assert params == []


def test_linked_to_can_be_turned_around():
    sql, _ = transaction_query({"linked_to": ["Not linked"], "linked_to_op": "is not"})
    where = sql.split(" WHERE ")[-1]
    assert LINK_KINDS["Not linked"] in where and " IS NOT TRUE)" in where


def test_text_is_and_like_wildcards_are_literal():
    sql, params = income_query({"source_contains": "Salary", "source_contains_op": "is",
                                "notes_contains": "50%_a\\b"})
    assert "LOWER(TRIM(i.source)) = LOWER(%s)" in sql and "IS NOT TRUE" not in sql
    assert params == ["Salary", "%50\\%\\_a\\\\b%"]


def test_csv_name_and_accents():
    import pandas as pd
    from modules.record_editor.common import csv_bytes, csv_name
    dates = {"date_from": date(2030, 1, 1), "date_to": date(2030, 12, 31)}
    assert csv_name("expenses", dates) == "expenses_2030-01-01_to_2030-12-31.csv"
    assert csv_name("income", {}, ["Deposit account", "Month"]) == (
        "income_all_dates_by_deposit_account_month.csv")
    assert csv_name("income", {"date_to": date(2030, 1, 1)}) == "income_start_to_2030-01-01.csv"
    assert csv_bytes(pd.DataFrame({"a": ["Café"]})).decode("utf-8-sig") == "a\nCafé\n"


def test_active_filters_in_words():
    from modules.record_editor.common import active_filters
    dates = {"date_from": date(2030, 1, 1), "date_to": date(2030, 12, 31)}
    assert active_filters({**dates, "categories": ["Gas"], "categories_op": "is not",
                           "categories_text": "Category is not Gas", "trips_text": ""}) == [
        "2030-01-01 to 2030-12-31", "Category is not Gas"]
    assert active_filters({}) == ["All dates"]
    assert active_filters({"date_from": date(2030, 1, 1)}) == ["from 2030-01-01"]
    assert active_filters({"date_to": date(2030, 1, 1)}) == ["up to 2030-01-01"]


def test_typed_text_is_shown_as_typed():
    from modules.record_editor.common import _plain
    assert _plain("Items contains $5 *a_b*") == r"Items contains \$5 \*a\_b\*"
