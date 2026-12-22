"""The shared money rules (utils/money_rules.py) and the Historical view data."""
import datetime as dt
from decimal import Decimal as D

from modules.historical import view_data as vd
from modules.historical import charts
from modules.monthly_stats.components.spending_table import BUDGET, breakdown_rows
from utils import money_rules as r

JAN, FEB = dt.date(2025, 1, 1), dt.date(2025, 2, 1)
DEC24 = dt.date(2024, 12, 1)


def facts():
    return r.MonthFacts(
        income=[
            (JAN, "Salary", False, True, D("8000")),
            (FEB, "Salary", False, True, D("8000")),
            (JAN, "Interest Earning", False, True, D("100")),  # monthly interest = earning
            (FEB, "Capital Gain", True, False, D("500")),      # one-time, straight to a fund
            (FEB, "Bonus", True, False, D("1000")),            # one-time, straight to a fund
            (DEC24, "Salary", False, True, D("7000")),
        ],
        spending=[
            (JAN, "Grocery", D("600")), (JAN, "Car", D("200")), (JAN, "Others", D("50")),
            (FEB, "Grocery", D("400")), (FEB, "Food Outside", D("300")),
            (DEC24, "Grocery", D("500")),
        ],
        saved=[
            (JAN, "House", D("2150")), (JAN, "Retirement", D("4000")), (JAN, "Travel", D("1000")),
            (JAN, "Medium", D("1000")),
            (FEB, "House", D("2150")), (FEB, "Retirement", D("4000")),
        ],
        direct_income=[
            (FEB, "Retirement", "Capital Gain", D("500")),
            (FEB, "Medium", "Bonus", D("1000")),
        ],
        drawdown=[(FEB, D("300"))],
        fund_spending=[(FEB, "Car", "Medium", D("3000"))],
        withdrawals=[(FEB, "Medium", D("3000")), (FEB, "Emergency", D("300"))],
        house_from_funds=[(FEB, "Medium", D("5000"))],
    )


def year(view, y=2025):
    return view.totals[y]


def test_money_in_and_out_by_rule():
    t = year(r.totals_by_period(facts(), "House", lambda m: m.year))
    assert t.earning == D("16100")                  # salary + monthly interest
    assert t.one_time_income == D("1500")           # ticked "exclude from monthly"
    assert t.drawdown == D("300")
    assert t.total_cash == D("16400")
    assert t.housing == D("4300")                   # house transfer = housing
    assert t.non_housing == D("1550")
    assert t.regular_spending == D("5850")
    assert t.paid_from_funds == D("8000")           # car repair + moved to the house fund
    assert t.saved_by_fund == {"Retirement": D("8000"), "Travel": D("1000"), "Medium": D("1000")}
    assert "House" not in t.saved_by_fund
    assert t.house_from_by_fund == {"Medium": D("5000")}
    assert r.long_term_saving(t, "Retirement", "Medium") == D("9000")  # deposits only


def test_yearly_check_is_zero_when_every_month_is_split():
    t = year(r.totals_by_period(facts(), "House", lambda m: m.year))
    check = r.money_check(t)
    assert [l.label for l in check.money_in][0] == "Monthly earning"
    assert "Saved from monthly earning" in [l.label for l in check.saved]
    # Money taken from funds to spend is both in and spent (3000 car + 5000
    # house); travel is left out of Historical.
    taken_in = {l.label: l.amount for l in check.money_in}["From funds: to pay spending"]
    spent = {l.label: l.amount for l in check.spent}
    assert spent["Housing paid from funds (moved into House)"] == D("5000")
    assert spent["Non-housing paid from funds (ticked expenses)"] == D("3000")
    assert taken_in == D("8000")
    assert [l.label for l in check.new_money] == ["Monthly earning", "One-time income"]
    assert check.total(check.new_money) == D("17600")  # 16100 earning + 1500 one-time
    # 10000 saved + 1500 one-time - 300 drawdown - 8000 taken to spend
    assert t.net_added_to_funds == D("3200")
    # Jan: 8100 - 850 - 2150 - 6000 = -900 (over-split); Feb: 8300 - 700 - 6150 = 1450
    assert check.not_split == D("550")
    assert check.not_split == t.not_split


def test_loans_out_is_left_out_of_historical():
    f = facts()
    f.fund_moves = [
        (JAN, "Medium", "Loans out", D("2000")),   # lent from savings
        (FEB, "Loans out", "Medium", D("500")),    # part repaid
        (FEB, "Medium", "Retirement", D("100")),   # between saving funds
    ]
    base = year(r.totals_by_period(facts(), "House", lambda m: m.year))
    t = year(r.totals_by_period(f, "House", lambda m: m.year, loans_fund="Loans out"))
    # Not spending, not income: every total stays as without the loan.
    assert t.paid_from_funds == base.paid_from_funds == D("8000")
    assert t.net_added_to_funds == base.net_added_to_funds
    assert r.money_check(t).not_split == r.money_check(base).not_split
    assert "Lent out" not in " ".join(l.label for l in r.money_check(t).spent)
    # Per fund: a move between saving funds lowers / raises deposits; money
    # lent (minus repaid) is taken out of Medium. Loans out has no row.
    assert t.transfers_by_fund == {"Medium": D("-100"), "Retirement": D("100")}
    assert t.spent_moves_by_fund == {"Medium": D("1500")}
    sel = vd.select(f, "House", 2025, average=False, loans_fund="Loans out")
    df = vd.fund_table_frame(sel, ["House", "Loans out"], ["Retirement", "Medium"])
    medium = df[df.Fund == "Medium"].iloc[0]
    assert medium["Deposits"] == 1000 + 1000 - 100      # saved + one-time - moved out
    assert medium["Withdrawals"] == 3000 + 1500         # car + lent (net of repaid)
    assert medium["Net change"] == 1900 - 4500
    retirement = df[df.Fund == "Retirement"].iloc[0]
    assert retirement["Deposits"] == 8000 + 500 + 100
    assert "Loans out" not in set(df.Fund)


def test_not_split_months_lists_each_month_off():
    gaps = vd.not_split_months(facts(), "House", {2025})
    assert list(gaps.month) == [JAN, FEB]
    assert list(gaps.gap) == [-900.0, 1450.0]
    assert vd.not_split_months(facts(), "House", {2026}).empty


def test_category_order_is_fixed():
    names = ["Others", "Zoo", "Car", "apple", "Grocery", "Food Outside"]
    assert r.category_order(names, ["Grocery", "Food Outside", "Car"]) == [
        "Grocery", "Food Outside", "Car", "apple", "Zoo", "Others"]
    assert r.category_order(["Others", "Gas"], ["Grocery"]) == ["Gas", "Others"]


def test_share_and_per_month():
    assert r.share(D("1"), D("4")) == 0.25
    assert r.share(D("1"), D("0")) is None
    assert r.per_month(D("1200"), 12) == 100.0
    assert r.per_month(D("50"), 0) == 50.0


def test_regular_spending_uses_the_database_rule():
    assert "expense_counts_in_monthly_saving(x.exclude_from_monthly" in r.regular_spending_sql("x")


def test_all_years_view_averages_per_month():
    sel = vd.select(facts(), "House", vd.ALL_YEARS, average=True)
    assert sel.keys == [2024, 2025]
    df = vd.spending_frame(sel)
    housing_2025 = df[(df.label == "2025") & (df.part == r.HOUSING)].iloc[0]
    assert housing_2025.amount == 2150.0             # 4300 over 2 months
    y25 = df[df.label == "2025"].set_index("part")
    assert y25.loc[r.HOUSING_FROM_FUNDS].amount == 2500.0       # 5000 moved to House / 2
    assert y25.loc[r.NON_HOUSING_FROM_FUNDS].amount == 1500.0   # 3000 car repair / 2
    assert list(y25.index) == [r.HOUSING, r.HOUSING_FROM_FUNDS, r.NON_HOUSING,
                               r.NON_HOUSING_FROM_FUNDS]
    assert r.HOUSING_FROM_FUNDS not in set(df[df.label == "2024"].part)
    totals = vd.select(facts(), "House", vd.ALL_YEARS, average=False)
    df = vd.spending_frame(totals)
    assert df[(df.label == "2025") & (df.part == r.HOUSING)].iloc[0].amount == 4300.0


def test_one_year_view_compares_the_same_category_with_last_year():
    sel = vd.select(facts(), "House", 2025, average=True)
    assert sel.labels == ["Jan", "Feb"]
    (now, cats, months), before = vd.kpi_period(sel)
    assert months == 2 and now.earning == D("16100")
    assert before is not None and before[0].earning == D("7000")
    cats = vd.category_frame(sel, ["Grocery", "Food Outside", "Car"])
    # From earning only: the 3000 car repair paid from Medium is left out, so
    # it can't change every %. Most to least, Others last.
    assert list(cats.category) == ["Grocery", "Food Outside", "Car", "Others"]
    grocery = cats[cats.category == "Grocery"].iloc[0]
    assert grocery.amount == 500.0                  # (600 + 400) / 2 months
    assert round(grocery.change, 4) == 0.0          # 2024: 500 in 1 month
    car = cats[cats.category == "Car"].iloc[0]
    assert car.amount == 100.0                      # 200 regular / 2, funds left out
    assert car.change == vd.NEW                     # no Car in 2024
    assert vd.fund_breakdown(sel) == {"Car": {"Medium": D("3000")}}
    # Adds up to the non-housing part of the Regular spending card.
    assert round(grocery.share, 4) == round(1000 / 1550, 4)
    assert cats.amount.sum() * 2 == float(now.non_housing)


def test_where_each_dollar_went_adds_up_to_100_percent_of_total_cash():
    sel = vd.select(facts(), "House", 2025, average=True)
    df = vd.dollar_frame(sel, ["Retirement", "Travel"])
    feb = df[df.label == "Feb"]
    assert abs(feb["share"].sum() - 1) < 1e-9
    assert vd.NOT_SPLIT in set(feb.part)
    saved = vd.saving_total_frame(sel)
    assert list(saved.amount) == [6000.0, 4000.0]


def test_saving_rate_trend_uses_deposits_only():
    sel = vd.select(facts(), "House", 2025, average=True)
    df = vd.saving_trend_frame(sel, "Retirement", "Medium")
    jan, feb = df.iloc[0], df.iloc[1]
    assert round(jan.saving_rate, 4) == round(6000 / 8100, 4)
    assert round(jan.long_term_rate, 4) == round(5000 / 8100, 4)
    assert round(feb.long_term_rate, 4) == 0.5       # the 3000 withdrawal is not taken off
    assert vd.withdrawn(sel, "Medium") == D("3000")


def test_income_type_comes_from_the_exclude_tick():
    sel = vd.select(facts(), "House", 2025, average=False)
    df = vd.income_frame(facts(), sel)
    types = dict(zip(df.source, df.type))
    assert types["Interest Earning"] == vd.MONTHLY_EARNING
    assert types["Capital Gain"] == vd.ONE_TIME
    assert set(df[df.source == "Salary"].recurring) == {True}


def test_change_labels():
    assert "▲ +12.30%" in charts.change_label(0.123)
    assert "▼ -8.10%" in charts.change_label(-0.081)
    assert "new" in charts.change_label(vd.NEW)
    assert charts.change_label(None) == ""


def test_monthly_saving_table_is_housing_and_non_housing():
    rows = breakdown_rows(800, 2150, 8000)
    assert list(rows["Spending"]) == [r.HOUSING, r.NON_HOUSING, "Total spending"]
    assert list(rows[BUDGET]) == [2150.0, 800.0, 2950.0]
    assert "Percentage (of Income)" not in rows.columns


def test_fund_table_deposits_include_other_money_so_all_years_ends_at_the_balance():
    f = facts()
    f.other_deposits = [(JAN, "Medium", D("250"))]   # friend's money, opening balance
    sel = vd.select(f, "House", 2025, average=False)
    df = vd.fund_table_frame(sel, ["House"], ["Retirement", "Medium"])
    before = vd.fund_table_frame(vd.select(facts(), "House", 2025, average=False),
                                 ["House"], ["Retirement", "Medium"])
    medium = df[df.Fund == "Medium"].iloc[0]
    old = before[before.Fund == "Medium"].iloc[0]
    assert "Other money in" not in df.columns
    assert medium["Deposits"] == old["Deposits"] + 250
    assert medium["Net change"] == medium["Deposits"] - medium["Withdrawals"]
    # Not my money in: the money check is unchanged.
    t = year(r.totals_by_period(f, "House", lambda m: m.year))
    assert r.money_check(t).not_split == D("550")


def test_retirement_counts_net_fund_transfers_in():
    from decimal import Decimal as D
    from utils.money_rules import PeriodTotals, moved_in_by_fund, retirement_total
    t = PeriodTotals(
        saved_by_fund={"Retirement": D("100")},
        direct_income_by_fund={"Retirement": D("20")},
        transfer_pairs={("Medium", "Retirement"): D("50"), ("Retirement", "Medium"): D("10"),
                        ("Emergency", "Retirement"): D("5"),
                        ("Retirement", "RRSP fund"): D("30"),  # inside the group
                        ("Medium", "Emergency"): D("7")},
    )
    group = ["Retirement", "RRSP fund"]
    assert moved_in_by_fund(t, group) == {"Medium": D("40"), "Emergency": D("5")}
    assert retirement_total(t, group) == D("165")
