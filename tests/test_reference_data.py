from utils import reference_data as rd


def test_lists_come_from_the_tables():
    assert rd.get_accounts()[0] == "Main Chequing"
    assert "House" in rd.get_fund_categories()
    assert rd.get_default_spending_account() == "Main Chequing"


def test_keep_adds_a_hidden_value_once():
    assert rd.get_accounts(keep="Old Closed Account")[-1] == "Old Closed Account"
    assert rd.get_accounts(keep="Main Chequing").count("Main Chequing") == 1


def test_system_categories_are_hidden_from_forms_only():
    assert "House" not in rd.get_expense_categories()
    assert "House" in rd.get_expense_categories(include_system=True)


def test_summary_accounts_have_a_label():
    assert all(label for _, label in rd.get_summary_accounts())


def test_index_of_falls_back():
    assert rd.index_of(["a", "b"], "b") == 1
    assert rd.index_of(["a", "b"], None) == 0
    assert rd.index_of(["a", "b"], "z", default=1) == 1


def test_travel_detection_uses_home_regions_and_rules():
    from modules.upload_pdf.middle_layer.travel_category import categorize_description_travel

    assert categorize_description_travel("SUPERSTORE VICTORIA BC") is None
    assert categorize_description_travel("CAFE TORONTO ON") == "Traveling"
    assert categorize_description_travel("PHONECO BILL ON") is None
    assert categorize_description_travel("AGODA HOTEL BC") == "Traveling"


def test_no_home_region_means_no_region_travel(monkeypatch):
    from modules.upload_pdf.middle_layer.travel_category import categorize_description_travel

    monkeypatch.setattr(rd, "get_merchant_keywords", lambda kind: [])
    import modules.upload_pdf.middle_layer.travel_category as tc
    monkeypatch.setattr(tc, "get_merchant_keywords", lambda kind: [])
    assert categorize_description_travel("CAFE TORONTO ON") is None


def test_category_rules_keep_their_order():
    assert list(rd.get_merchant_category_rules()) == ["SUPERSTORE", "STARBUCKS"]


def test_settings_come_from_the_table():
    from decimal import Decimal

    assert rd.get_setting_amount("biweekly_income") == Decimal("2000.00")
    assert rd.get_setting_amount("unknown") == Decimal("0")
    assert rd.get_mortgage_history()[2024]["interest"] == Decimal("9000.00")


def test_years_run_from_first_data_year_to_next_year():
    import datetime

    years = rd.get_years()
    assert years[0] == 2023
    assert years[-1] == datetime.date.today().year + 1


def test_mortgage_history_adds_current_year_from_totals():
    from decimal import Decimal

    from modules.house_expenses.components.kpi import build_mortgage_history_rows

    rows = build_mortgage_history_rows(Decimal("10000"), Decimal("12000"), 2025)
    assert rows == [
        (2024, Decimal("8000.00"), Decimal("9000.00")),
        (2025, Decimal("2000.00"), Decimal("3000.00")),
    ]


def test_income_sources_come_from_the_table():
    from utils import reference_data as rd
    assert rd.get_income_sources() == ["Salary", "Interest Earning", "Other"]
    assert rd.get_income_sources(keep="Old Gig")[-1] == "Old Gig"
    assert rd.get_investment_sources() == ("Interest Earning",)


def test_expense_fund_list_leaves_out_emergency_type():
    from utils.funds import FundSetting, expense_fund_names

    settings = [
        FundSetting("Rainy Day", fund_type="emergency", is_cover_fund=True),
        FundSetting("Traveling Funds", fund_type="short_term", is_trip_fund=True),
        FundSetting("House", fund_type="house"),
    ]
    names = ["House", "Rainy Day", "Traveling Funds", "Others"]
    assert expense_fund_names(names, settings) == ["House", "Traveling Funds", "Others"]
    # An old expense already paid from it still shows its fund.
    assert "Rainy Day" in expense_fund_names(names, settings, keep="Rainy Day")


def test_expense_fund_picker_reads_the_fund_types():
    assert rd.get_expense_fund_categories() == rd.get_fund_categories()
