"""Stage 1 polish: Transactions "last rows" by type and the Historical income
chart order (no numbers change)."""
import pandas as pd

from backend.transaction_backend import LAST_ROWS_LIMIT, last_transactions_query
from modules.historical.charts import income_chart


def test_last_rows_follow_the_picked_type():
    assert "transaction_type IN ('Transfer In', 'Transfer Out')" in \
        last_transactions_query("Account Transfer")
    assert "WHERE fund_transfer" in last_transactions_query("Fund Transfer")
    assert "WHERE others_money" in last_transactions_query("Deposit / Withdrawal")
    assert "WHERE" not in last_transactions_query(None)
    assert f"LIMIT {LAST_ROWS_LIMIT}" in last_transactions_query("Fund Transfer")
    assert LAST_ROWS_LIMIT == 10


def test_income_chart_keeps_jan_to_dec_order():
    # The first source starts in March, so plotly alone would put Mar first.
    df = pd.DataFrame([
        {"label": "Mar", "source": "Salary", "amount": 10.0},
        {"label": "Jan", "source": "Cash back", "amount": 1.0},
        {"label": "Feb", "source": "Cash back", "amount": 1.0},
        {"label": "Mar", "source": "Cash back", "amount": 1.0},
    ])
    fig = income_chart(df, ["Jan", "Feb", "Mar", "Apr"])
    assert list(fig.layout.xaxis.categoryarray) == ["Jan", "Feb", "Mar"]
    assert fig.layout.xaxis.categoryorder == "array"


def test_income_colors_stay_the_same_in_every_year():
    names = ["Salary", "Dividend", "Bonus"]
    only_bonus = pd.DataFrame([{"label": "2024", "source": "Bonus", "amount": 5.0}])
    all_three = pd.DataFrame([
        {"label": "2025", "source": s, "amount": 1.0} for s in ["Bonus", "Dividend", "Salary"]])
    one = {t.name: t.marker.color for t in income_chart(only_bonus, names=names).data}
    three = {t.name: t.marker.color for t in income_chart(all_three, names=names).data}
    assert one["Bonus"] == three["Bonus"]
    assert len(set(three.values())) == 3
    # Stack order follows the list, not the order the rows came in.
    assert [t.name for t in income_chart(all_three, names=names).data] == names


def test_income_colors_grey_for_not_set_and_unlisted_names_get_a_colour():
    from modules.historical.charts import INCOME_UNSET_COLOR, income_colors
    colors = income_colors(["Company A", "(not set)", "Company B"])
    assert colors["(not set)"] == INCOME_UNSET_COLOR
    assert colors["Company A"] != colors["Company B"]
    df = pd.DataFrame([{"label": "Jan", "payer": "New payer", "amount": 1.0}])
    fig = income_chart(df, by="payer", names=["Company A"])
    assert fig.data[0].marker.color is not None
