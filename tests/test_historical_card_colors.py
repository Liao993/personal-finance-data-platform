"""KPI card colours, and the fixed colours of the "By category" chart."""
from modules.historical import charts
from utils.card_colors import DETAIL, MAIN


def test_cards_use_only_the_two_shared_colours():
    assert set(charts.CARD_COLORS.values()) == {MAIN, DETAIL}
    css = charts.card_css()
    for name in charts.CARD_COLORS:
        assert f".st-key-historical_card_{name} {{" in css


def test_category_chart_colours_do_not_depend_on_the_period():
    fixed = {"Grocery": charts.GROCERY_COLOR, "Car": charts.CAR_COLOR}
    few = charts.category_month_colors(["Housing", "Car"], fixed)
    many = charts.category_month_colors(["Housing", "Grocery", "Food", "Car", "Other"], fixed)
    assert few["Car"] == many["Car"] == charts.CAR_COLOR
    assert many["Grocery"] == charts.GROCERY_COLOR
    assert many["Housing"] == charts.HOUSING_COLOR
    assert len(set(many.values())) == len(many)
