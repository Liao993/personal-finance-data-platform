"""Portfolio: holdings by fund + asset class, target % per fund (by market value)."""
from decimal import Decimal

import pandas as pd
import pytest
from pydantic import ValidationError

from backend import portfolio_backend as pb
from models.portfolio_models import Holding
from utils import portfolio_allocation as pa

BASE = dict(ticker="xeqt.to", asset_type="ETF", account_name="TFSA Growth",
            units=1, currency="CAD")


def test_holding_fund_and_asset_class_are_optional_and_checked():
    holding = Holding(**BASE)
    assert holding.fund_category is None and holding.asset_class is None
    assert Holding(**BASE, asset_class="").asset_class is None
    assert Holding(**BASE, asset_class="Bond ETF").asset_class == "Bond ETF"
    with pytest.raises(ValidationError):
        Holding(**BASE, asset_class="Crypto")
    with pytest.raises(ValidationError):
        Holding(**BASE, fund_category="Not A Fund")


def test_cash_is_an_asset_type_and_old_categories_are_not_needed():
    cash = Holding(**{**BASE, "ticker": "cash", "asset_type": "Cash", "units": 2500})
    assert cash.ticker == "CASH" and cash.asset_type == "Cash"
    with pytest.raises(ValidationError):
        Holding(**{**BASE, "asset_type": "Crypto"})


def _holdings(rows):
    return pd.DataFrame(rows, columns=["fund_category", "asset_class", "account_name",
                                       "market_value_cad"])


HOLDINGS = _holdings([
    ("Retirement", "Global ETF", "TFSA", 700.0),
    ("Retirement", "Bond ETF", "RRSP", 300.0),
    ("Travel", "HISA / Cash ETF", "HISA", 500.0),
    (None, None, "TFSA", 100.0),
    ("Retirement", "Global ETF", "TFSA", None),  # no price yet: left out
])
TARGETS = pd.DataFrame(
    [("Retirement", "Global ETF", Decimal("60")), ("Retirement", "Bond ETF", Decimal("30")),
     ("Retirement", "US ETF", Decimal("10"))],
    columns=["fund_category", "asset_class", "target_pct"],
)


def test_each_fund_is_its_own_100_percent_with_gap_and_trade():
    result = pa.fund_allocation(HOLDINGS, TARGETS, ["Global ETF", "US ETF", "Bond ETF"],
                                ["Retirement", "Travel"])
    retire = result[result["fund"] == "Retirement"].set_index("asset_class")
    # Class order follows the owner's order, a class with only a target shows.
    assert list(retire.index) == ["Global ETF", "US ETF", "Bond ETF"]
    assert retire.at["Global ETF", "actual_pct"] == pytest.approx(70)
    assert retire.at["Global ETF", "gap_pts"] == pytest.approx(10)
    assert retire.at["Global ETF", "to_trade"] == pytest.approx(-100)  # sell
    assert retire.at["US ETF", "to_trade"] == pytest.approx(100)       # buy
    assert retire["actual_pct"].sum() == pytest.approx(100)
    travel = result[result["fund"] == "Travel"]
    assert travel["target_pct"].tolist() == [0.0]
    # Funds in display order, holdings with no fund last.
    assert list(dict.fromkeys(result["fund"])) == ["Retirement", "Travel", pa.NO_FUND]
    no_fund = result[result["fund"] == pa.NO_FUND]
    assert no_fund["asset_class"].tolist() == [pa.NO_CLASS]


def test_a_fund_with_targets_but_no_holdings_is_all_to_buy():
    result = pa.fund_allocation(_holdings([]), TARGETS)
    assert set(result["fund"]) == {"Retirement"}
    assert (result["value"] == 0).all() and (result["to_trade"] == 0).all()


def test_account_mix_rows_add_up_to_100():
    mix = pa.account_mix(HOLDINGS, "fund", ["Travel", "Retirement"])
    assert list(mix.columns) == ["Value", "Travel", "Retirement", pa.NO_FUND]
    tfsa = mix.loc["TFSA"]
    assert tfsa["Value"] == pytest.approx(800)
    assert tfsa["Retirement"] == pytest.approx(87.5)
    assert mix.drop(columns="Value").sum(axis=1).tolist() == pytest.approx([100, 100, 100])


def test_account_mix_columns_have_a_100_total_row():
    mix = pa.account_mix(HOLDINGS, "fund", ["Travel", "Retirement"])
    table = pa.account_mix_columns(mix)
    assert list(table.index) == ["Travel", "Retirement", pa.NO_FUND, "Total"]
    assert list(table.columns) == list(mix.index)
    assert table.loc["Total"].tolist() == pytest.approx([100, 100, 100])
    assert table.loc["Retirement", "TFSA"] == pytest.approx(87.5)


def test_account_mix_by_account_type_adds_accounts_of_a_type_together():
    holdings = pd.DataFrame(
        [("Retirement", "Global ETF", "TFSA A", "TFSA", 600.0),
         ("Travel", "Global ETF", "TFSA B", "TFSA", 200.0),
         ("Travel", "HISA / Cash ETF", "Notice", "Cash", 500.0),
         ("Retirement", "Bond ETF", "Broker", None, 100.0),
         ("Retirement", "Bond ETF", "RRSP 1", "RRSP", 300.0)],
        columns=["fund_category", "asset_class", "account_name", "account_type",
                 "market_value_cad"],
    )
    order = ["Cash", "Non-registered", "TFSA", "RRSP"]
    mix = pa.account_mix(holdings, "fund", ["Retirement", "Travel"],
                         group="account_type", group_order=order)
    # Admin order, types with no holdings left out, (No type) last.
    assert list(mix.index) == ["Cash", "TFSA", "RRSP", pa.NO_ACCOUNT_TYPE]
    assert mix.loc["TFSA", "Value"] == pytest.approx(800)
    assert mix.loc["TFSA", "Retirement"] == pytest.approx(75)
    table = pa.account_mix_columns(mix)
    assert table.loc["Total"].tolist() == pytest.approx([100, 100, 100, 100])


def test_account_mix_without_account_type_column_still_works():
    mix = pa.account_mix(HOLDINGS, "fund", group="account_type")
    assert list(mix.index) == [pa.NO_ACCOUNT_TYPE]


def test_each_fund_strategy_must_be_100_or_all_zero():
    assert pa.strategy_ok({"x": Decimal("60"), "y": Decimal("40")})
    assert pa.strategy_ok({"x": Decimal("0")})
    assert not pa.strategy_ok({"x": Decimal("99.99")})
    assert pa.strategy_total({"x": Decimal("60"), "y": 30.5}) == 90.5


class _Cursor:
    def __init__(self):
        self.executed = []

    def execute(self, sql, params=None):
        self.executed.append((sql, params))


def test_saving_one_fund_strategy_leaves_other_funds_alone():
    cursor = _Cursor()
    pb.write_fund_targets(cursor, "A", {"x": Decimal("100"), "y": Decimal("0")})
    assert cursor.executed[0] == (
        "DELETE FROM fund_asset_targets WHERE fund_category = %s", ["A"])
    assert len(cursor.executed) == 2
    assert cursor.executed[1][1] == ["A", "x", Decimal("100")]


ROW = dict(ticker="XEQT.TO", asset_type="ETF", account_name="TFSA Growth", units=10.0,
           currency="CAD", fund_category="Retirement Saving", asset_class="Global ETF",
           avg_book_price=None, notes=None)


def test_holdings_table_save_finds_adds_changes_and_deletes():
    original = [dict(ROW, id=1), dict(ROW, id=2, ticker="ZAG.TO", asset_class="Bond ETF")]
    edited = [
        dict(ROW, id=1, units=12.0),                     # changed
        dict(ROW, id=None, ticker="cash", asset_type="Cash", units=500.0,
             asset_class="HISA / Cash ETF"),             # added (ticker cleaned)
        dict(id=None, ticker=None, units=float("nan"), account_name=None),  # empty row
    ]                                                    # id 2 deleted
    inserts, updates, deletes, errors = pb.find_holding_changes(original, edited)
    assert errors == []
    assert [h["ticker"] for h in inserts] == ["CASH"]
    assert updates == [(1, pb.find_holding_changes(original, edited)[1][0][1])]
    assert updates[0][1]["units"] == 12.0
    assert deletes == [2]


def test_holdings_table_save_unchanged_rows_are_not_updated():
    original = [dict(ROW, id=1, notes=float("nan"))]
    edited = [dict(ROW, id=1, notes="")]
    assert pb.find_holding_changes(original, edited) == ([], [], [], [])


def test_one_bad_row_means_nothing_is_saved_and_the_row_is_named():
    original = [dict(ROW, id=1)]
    edited = [dict(ROW, id=1, asset_class="Crypto"),
              dict(ROW, id=None, ticker="VFV.TO", units=0)]
    _, _, deletes, errors = pb.find_holding_changes(original, edited)
    assert deletes == []  # a row with an error is never deleted
    assert any(e.startswith("Row 1 (XEQT.TO): asset_class") for e in errors)
    assert any(e.startswith("Row 2 (VFV.TO): units") for e in errors)


def test_apply_holding_changes_writes_every_field():
    cursor = _Cursor()
    holding = dict(ROW)
    pb.apply_holding_changes(cursor, [holding], [(1, holding)], [2])
    (ins, ins_params), (upd, upd_params), (dele, del_params) = cursor.executed
    assert ins.startswith("INSERT INTO portfolio_holdings (ticker, asset_type")
    assert upd.endswith("WHERE id = %s") and upd_params[-1] == 1
    assert del_params == [2]


def test_duplicate_lots_group_the_same_holding_only():
    df = pd.DataFrame([
        dict(ROW, id=1), dict(ROW, id=3), dict(ROW, id=2, fund_category=None),
        dict(ROW, id=4, fund_category=None), dict(ROW, id=5, account_name="RRSP"),
    ])
    assert sorted(pb.duplicate_lots(df)) == [[1, 3], [2, 4]]


def test_merge_lots_keeps_the_first_row():
    cursor = _Cursor()
    assert pb.merge_lots(cursor, [[1, 3, 7]]) == 2
    assert cursor.executed[0][1] == [[1, 3, 7], 1]
    assert cursor.executed[1][1] == [[3, 7]]


def test_average_book_price_is_optional_positive_and_ignored_for_cash():
    assert Holding(**BASE).avg_book_price is None
    assert Holding(**BASE, avg_book_price="26.5").avg_book_price == 26.5
    with pytest.raises(ValidationError):
        Holding(**BASE, avg_book_price=0)
    cash = Holding(**{**BASE, "asset_type": "Cash", "avg_book_price": 5})
    assert cash.avg_book_price is None


def test_book_value_and_gain_in_cad():
    df = pd.DataFrame([
        dict(asset_type="ETF", units=10.0, avg_book_price=20.0, currency="CAD",
             market_value_cad=250.0),
        dict(asset_type="Stock", units=2.0, avg_book_price=100.0, currency="USD",
             market_value_cad=300.0),
        dict(asset_type="ETF", units=5.0, avg_book_price=float("nan"), currency="CAD",
             market_value_cad=50.0),
        dict(asset_type="Cash", units=1000.0, avg_book_price=float("nan"), currency="CAD",
             market_value_cad=1000.0),
    ])
    pb.add_book_values(df, 1.5)
    assert df["book_value_cad"].tolist()[:2] == [200.0, 300.0]
    assert df["gain_cad"].tolist()[:2] == [50.0, 0.0]
    assert pd.isna(df.at[2, "gain_cad"])          # unknown book price
    assert df.at[3, "book_value_cad"] == 1000.0 and df.at[3, "gain_cad"] == 0.0


def test_gain_summary_leaves_out_unknown_book_prices():
    df = pd.DataFrame({"book_value_cad": [200.0, None], "gain_cad": [50.0, None]})
    assert pa.gain_summary(df) == {"book": 200.0, "gain": 50.0, "pct": 25.0, "missing": 1}


STEPS = [(10.0, 25.0), (8.0, 20.0), (20.0, 30.0), (15.0, 25.0)]


@pytest.mark.parametrize("from_high,expected", [
    (-7.99, None), (-8.0, (1, 8.0, 20.0)), (-9.5, (1, 8.0, 20.0)),
    (-10.0, (2, 10.0, 25.0)), (-16.0, (3, 15.0, 25.0)), (-35.0, (4, 20.0, 30.0)),
    (2.0, None), (None, None),
])
def test_dip_step_is_the_deepest_step_reached(from_high, expected):
    assert pa.dip_step(from_high, STEPS) == expected


def test_dip_signals_only_for_etfs_with_a_52_week_high():
    df = pd.DataFrame([
        dict(asset_type="ETF", current_price=27.0, high_52w=30.0, gain_cad=10.0,
             book_value_cad=100.0),
        dict(asset_type="ETF", current_price=29.5, high_52w=30.0, gain_cad=None,
             book_value_cad=None),
        dict(asset_type="Stock", current_price=50.0, high_52w=100.0, gain_cad=-5.0,
             book_value_cad=50.0),
        dict(asset_type="ETF", current_price=10.0, high_52w=None, gain_cad=None,
             book_value_cad=None),
    ])
    out = pa.add_dip_signals(df, STEPS)
    assert out.at[0, "from_high_pct"] == pytest.approx(-10.0)
    assert out["dip_action"].tolist() == [
        "Step 2 · buy 25%", "Hold", "No signal · no EPS data", ""]
    assert out["gain_pct"].tolist()[0] == 10.0 and out.at[2, "gain_pct"] == -10.0
    assert pd.isna(out.at[2, "from_high_pct"])  # stocks: never vs the 52-week high


def test_52_week_high_is_the_highest_daily_high():
    from backend.live_price_fetch import high_from_history
    hist = pd.DataFrame({"High": [10.0, 12.5, 11.0]},
                        index=pd.to_datetime(["2025-01-02", "2025-06-03", "2025-12-01"]))
    high, when = high_from_history(hist)
    assert high == 12.5 and str(when) == "2025-06-03"
    assert high_from_history(pd.DataFrame()) == (None, None)


def _sample_holdings():
    return pd.DataFrame({
        "ticker": ["XEQT.TO", "AAPL", "CASH", "VFV.TO", "ZAG.TO"],
        "fund_category": ["Retirement", "Retirement", "Medium", "Medium", None],
        "account_name": ["TFSA", "RRSP", "Notice", "TFSA", "RRSP"],
        "asset_class": ["Global ETF", "Stock", "Cash", "US ETF", None],
        "asset_type": ["ETF", "Stock", "Cash", "ETF", "ETF"],
        "dip_step": [1, None, None, 3, None],
        "dip_action": ["Step 1: buy 20%", "", "", "Step 3: buy 25%", "Hold"],
        "gain_cad": [420.0, 675.0, 0.0, 800.0, -90.0],
        "gain_pct": [13.2, 33.3, 0.0, 16.7, -4.1],
        "from_high_pct": [-9.1, None, None, -17.6, -1.4],
        "market_value_cad": [4000.0, 2700.0, 2500.0, 5600.0, 2100.0],
        "book_value_cad": [3580.0, 2025.0, 2500.0, 4800.0, 2190.0],
    })


def test_filter_by_fund_blank_and_action():
    from utils.portfolio_allocation import filter_and_sort_holdings
    df = _sample_holdings()
    out = filter_and_sort_holdings(df, {"Fund": ["(No fund)"]})
    assert out["ticker"].tolist() == ["ZAG.TO"]
    out = filter_and_sort_holdings(df, {"Account": ["TFSA", "RRSP"]}, ["Step 3", "Hold"])
    assert sorted(out["ticker"]) == ["VFV.TO", "ZAG.TO"]
    out = filter_and_sort_holdings(df, {}, ["No signal"])
    assert sorted(out["ticker"]) == ["AAPL", "CASH"]


def test_sort_numbers_text_and_reverse():
    from utils.portfolio_allocation import filter_and_sort_holdings
    df = _sample_holdings()
    out = filter_and_sort_holdings(df, sort_label="Action (deepest dip first)")
    assert out["ticker"].tolist()[:2] == ["VFV.TO", "XEQT.TO"]
    out = filter_and_sort_holdings(df, sort_label="Potential gain / loss")
    assert out["ticker"].tolist() == ["VFV.TO", "AAPL", "XEQT.TO", "CASH", "ZAG.TO"]
    out = filter_and_sort_holdings(df, sort_label="Potential gain / loss", reverse=True)
    assert out["ticker"].tolist()[0] == "ZAG.TO"
    out = filter_and_sort_holdings(df, sort_label="From 52-wk high (furthest below first)")
    assert out["ticker"].tolist()[:3] == ["VFV.TO", "XEQT.TO", "ZAG.TO"]
    out = filter_and_sort_holdings(df, sort_label="Fund")
    assert out["ticker"].tolist()[-1] == "ZAG.TO"  # blank last
    assert out["fund_category"].tolist()[0] == "Medium"


def test_filter_values_blank_label():
    from utils.portfolio_allocation import filter_values
    assert filter_values(_sample_holdings(), "Asset class")[0] == "(Not set)"


def test_stock_zone_and_size_cap():
    from utils.portfolio_allocation import action_group, add_dip_signals
    figures = dict(eps_trailing=5.0, eps_forward=6.0, normal_pe=20.0)
    df = pd.DataFrame([
        dict(ticker="GROW", asset_type="Stock", fund_category="Ret", current_price=90.0,
             market_value_cad=300.0, **figures),     # P/E 15 = 25% below 20
        dict(ticker="BIG", asset_type="Stock", fund_category="Ret", current_price=90.0,
             market_value_cad=2000.0, **figures),    # same zone, 20% of the fund
        dict(ticker="ETF1", asset_type="ETF", fund_category="Ret", current_price=100.0,
             high_52w=105.0, market_value_cad=7700.0),
    ])
    stock_steps = [(0.0, 20.0), (10.0, 25.0), (20.0, 30.0)]
    out = add_dip_signals(df, STEPS, stock_steps, stock_cap_pct=5.0).set_index("ticker")
    assert out.loc["GROW", "dip_step"] == 3 and out.loc["GROW", "zone"] == "Strong buy"
    assert out.loc["GROW", "dip_action"] == "Strong buy · buy 30% · P/E 25% below normal"
    # BIG: same zone but over the size cap -> don't add, capped_step kept.
    assert bool(out.loc["BIG", "over_cap"]) and pd.isna(out.loc["BIG", "dip_step"])
    assert out.loc["BIG", "dip_action"] == "Strong buy · Over cap 20% · don't add"
    assert out.loc["BIG", "capped_step"] == 3 and action_group(out.loc["BIG"]) == "Over cap"
    assert out.loc["ETF1", "dip_action"] == "Hold"
    out = add_dip_signals(df, STEPS, stock_steps, stock_cap_pct=0).set_index("ticker")
    assert out.loc["BIG", "dip_step"] == 3


def test_strategy_signals_join_targets_and_filter():
    from utils.portfolio_allocation import add_dip_signals, fund_allocation, strategy_signals
    holdings = pd.DataFrame({
        "ticker": ["VFV.TO", "XEQT.TO", "ZAG.TO", "VFV.TO"],
        "asset_type": ["ETF", "ETF", "ETF", "ETF"],
        "fund_category": ["Ret", "Ret", "Ret", "Med"],
        "asset_class": ["US ETF", "Global ETF", "Bond ETF", "US ETF"],
        "account_name": ["TFSA", "TFSA", "RRSP", "TFSA"],
        "current_price": [140.0, 30.0, 14.0, 140.0],
        "high_52w": [170.0, 33.0, 14.2, 170.0],
        "market_value_cad": [2000.0, 6000.0, 2000.0, 1000.0],
    })
    targets = pd.DataFrame({
        "fund_category": ["Ret", "Ret", "Ret", "Med"],
        "asset_class": ["US ETF", "Global ETF", "Bond ETF", "US ETF"],
        "target_pct": [30.0, 50.0, 20.0, 100.0],
    })
    signals = add_dip_signals(holdings, STEPS)
    allocation = fund_allocation(holdings, targets)
    out = strategy_signals(signals, allocation)
    # ZAG is Hold -> not listed; VFV in both funds; Ret first (allocation order).
    assert list(zip(out["fund"], out["ticker"])) == [
        ("Med", "VFV.TO"), ("Ret", "VFV.TO"), ("Ret", "XEQT.TO")] or \
        list(zip(out["fund"], out["ticker"])) == [
        ("Ret", "VFV.TO"), ("Ret", "XEQT.TO"), ("Med", "VFV.TO")]
    ret_vfv = out[(out["fund"] == "Ret") & (out["ticker"] == "VFV.TO")].iloc[0]
    assert ret_vfv["gap_pts"] == pytest.approx(-10.0)  # 20% actual vs 30% target
    assert ret_vfv["to_trade"] == pytest.approx(1000.0)
    assert ret_vfv["measure"] == "52-week high" and ret_vfv["reference_price"] == 170.0
    # XEQT: 60% vs 50% target -> over; dropped by under_target_only.
    under = strategy_signals(signals, allocation, under_target_only=True)
    assert "XEQT.TO" not in under["ticker"].tolist()
    only = strategy_signals(signals, allocation, funds=["Ret"], classes=["US ETF"])
    assert only["ticker"].tolist() == ["VFV.TO"] and only["fund"].tolist() == ["Ret"]


def test_top_to_watch_under_target_first_and_shared_filter():
    from utils.portfolio_allocation import (add_class_gap, add_dip_signals, filter_and_sort_holdings,
                                            fund_allocation, top_to_watch)
    holdings = pd.DataFrame({
        "ticker": ["VFV.TO", "XEQT.TO", "ZAG.TO", "BIG"],
        "asset_type": ["ETF", "ETF", "ETF", "Stock"],
        "fund_category": ["Ret", "Ret", "Ret", "Ret"],
        "asset_class": ["US ETF", "Global ETF", "Bond ETF", "Growth"],
        "account_name": ["TFSA", "TFSA", "RRSP", "RRSP"],
        "current_price": [140.0, 29.0, 12.0, 50.0],
        "high_52w": [170.0, 33.0, 14.2, None],
        "avg_book_price": [None, None, None, 100.0],
        "market_value_cad": [2000.0, 6000.0, 1000.0, 1000.0],
    })
    targets = pd.DataFrame({"fund_category": ["Ret"] * 3,
                            "asset_class": ["US ETF", "Global ETF", "Bond ETF"],
                            "target_pct": [10.0, 50.0, 40.0]})
    allocation = fund_allocation(holdings, targets)
    signals = add_class_gap(add_dip_signals(holdings, STEPS, [(10.0, 25.0)], 5.0), allocation)
    top = top_to_watch(signals, allocation, 3)
    # ZAG (Bond, under target) first despite a shallower step; BIG over cap left out.
    assert top["ticker"].tolist()[0] == "ZAG.TO"
    assert "BIG" not in top["ticker"].tolist()
    assert len(top) == 3
    under = filter_and_sort_holdings(signals, under_target_only=True)
    assert under["ticker"].tolist() == ["ZAG.TO"]


# --- Account cash (chequing): live CASH rows per investment fund -------------
CASH = pd.DataFrame([
    {"fund": "Retirement", "account_name": "Main Chequing", "account_type": "Cash",
     "asset_class": "HISA / Cash ETF", "balance": Decimal("300.00")},
    {"fund": "Emergency", "account_name": "Main Chequing", "account_type": "Cash",
     "asset_class": "HISA / Cash ETF", "balance": Decimal("5000.00")},
])


def test_account_cash_becomes_read_only_cash_holdings():
    rows = pa.account_cash_holdings(CASH)
    assert list(rows["ticker"]) == ["CASH", "CASH"]
    assert set(rows["asset_type"]) == {"Cash"} and set(rows["currency"]) == {"CAD"}
    assert list(rows["fund_category"]) == ["Retirement", "Emergency"]
    assert list(rows["units"]) == [300.0, 5000.0]
    assert list(rows["market_value_cad"]) == [300.0, 5000.0]
    assert rows["gain_cad"].isna().all() and rows["book_value_cad"].isna().all()
    assert rows["is_auto"].all()
    assert pa.account_cash_holdings(CASH.iloc[0:0]).empty


def test_account_cash_counts_in_actual_vs_target_and_buy_sell():
    typed = _holdings([("Retirement", "Global ETF", "TFSA", 700.0)])
    both = pa.with_account_cash(typed, CASH)
    assert list(both["is_auto"]) == [False, True, True]
    targets = pd.DataFrame([
        {"fund_category": "Retirement", "asset_class": "Global ETF", "target_pct": 100},
    ])
    alloc = pa.fund_allocation(both, targets, fund_order=["Retirement", "Emergency"])
    ret = alloc[alloc.fund == "Retirement"].set_index("asset_class")
    # $1000 in the fund: 70% Global ETF, 30% cash -> buy $300 of Global ETF.
    assert ret.loc["Global ETF", "actual_pct"] == pytest.approx(70.0)
    assert ret.loc["Global ETF", "to_trade"] == pytest.approx(300.0)
    assert ret.loc["HISA / Cash ETF", "to_trade"] == pytest.approx(-300.0)


def test_no_account_cash_leaves_holdings_alone():
    typed = _holdings([("Retirement", "Global ETF", "TFSA", 700.0)])
    assert len(pa.with_account_cash(typed, CASH.iloc[0:0])) == 1
    assert len(pa.with_account_cash(typed.iloc[0:0], CASH)) == 2


def test_account_cash_stays_out_of_book_cost_and_gain():
    typed = pd.DataFrame([{"fund_category": "Retirement", "asset_class": "Global ETF",
                           "account_name": "TFSA", "market_value_cad": 1100.0,
                           "book_value_cad": 1000.0, "gain_cad": 100.0}])
    g = pa.gain_summary(pa.with_account_cash(typed, CASH))
    assert g == {"book": 1000.0, "gain": 100.0, "pct": 10.0, "missing": 0}
