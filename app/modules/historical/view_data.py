"""Shape the monthly facts into what the Historical Stats page draws.

Pure pandas, no database and no Streamlit, so it can be unit tested. The
money rules come from utils/money_rules.py.

Two views:
- All years: one bar per year. Amounts are per month on average (default) or
  the year's total; a year's months are the months that have any data.
- One year: one bar per month (a month is its own average), KPIs are the
  year's average per month or total, compared with the year before.
"""
from __future__ import annotations

from typing import Iterable

import datetime as dt
from dataclasses import dataclass
from decimal import Decimal

import pandas as pd  # type: ignore

from utils.money_rules import (
    HOUSING, HOUSING_FROM_FUNDS, NON_HOUSING, NON_HOUSING_FROM_FUNDS,
    OTHERS_CATEGORY,
    TOLERANCE, MonthFacts, PeriodTotals, PeriodView,
    category_order, long_term_saving, per_month, share, totals_by_period,
)

ALL_YEARS = "All years"
NOT_SPLIT = "Not split yet"
# Change vs the year before when the category had nothing that year.
NEW = "new"


def years_with_data(facts: MonthFacts) -> list[int]:
    view = totals_by_period(facts, house_fund="", period=lambda m: m.year)
    return sorted(view.totals)


def _year(month: dt.date) -> int:
    return month.year


def _month(month: dt.date) -> dt.date:
    return month


@dataclass
class Selection:
    """What the page shows: the bars (periods) and the KPI period."""

    view: PeriodView           # one entry per bar
    keys: list                 # bar keys in order (years or month dates)
    labels: list[str]          # bar labels
    year_view: PeriodView      # one entry per year (KPIs, check table)
    kpi_key: object            # year for KPIs, or ALL_YEARS
    average: bool

    def months(self, key) -> int:
        """Months to divide by for a bar: its months with data (1 for a month bar)."""
        return len(self.view.months.get(key, ())) or 1

    def scale(self, key) -> int:
        return self.months(key) if self.average else 1


def select(facts: MonthFacts, house_fund: str, year, average: bool,
           loans_fund: str | None = None) -> Selection:
    year_view = totals_by_period(facts, house_fund, _year, loans_fund)
    if year == ALL_YEARS:
        keys = sorted(year_view.totals)
        return Selection(year_view, keys, [str(k) for k in keys], year_view,
                         ALL_YEARS, average)
    month_view = totals_by_period(facts, house_fund, _month, loans_fund)
    keys = sorted(k for k in month_view.totals if k.year == year)
    return Selection(month_view, keys, [k.strftime("%b") for k in keys], year_view,
                     year, average)


def combined(view: PeriodView, keys) -> tuple[PeriodTotals, dict, int]:
    """Totals, categories (regular + paid from funds) and month count of
    several periods added up."""
    out = PeriodTotals()
    cats: dict[str, Decimal] = {}
    months: set = set()
    for key in keys:
        t = view.totals.get(key)
        if t is None:
            continue
        months |= view.months.get(key, set())
        out.add(t)
        for source in (view.categories, view.fund_categories):
            for cat, amount in source.get(key, {}).items():
                cats[cat] = cats.get(cat, Decimal("0")) + amount
    return out, cats, len(months)


def combined_split(view: PeriodView, keys) -> tuple[dict, dict]:
    """(regular, paid from funds) per category, several periods added up."""
    regular: dict[str, Decimal] = {}
    funds: dict[str, Decimal] = {}
    for key in keys:
        for target, source in ((regular, view.categories), (funds, view.fund_categories)):
            for cat, amount in source.get(key, {}).items():
                target[cat] = target.get(cat, Decimal("0")) + amount
    return regular, funds


def fund_breakdown(sel: Selection) -> dict:
    """{category: {fund: amount}} paid from funds in the KPI period."""
    out: dict[str, dict[str, Decimal]] = {}
    for key in kpi_keys(sel):
        for cat, funds in sel.year_view.fund_category_funds.get(key, {}).items():
            target = out.setdefault(cat, {})
            for fund, amount in funds.items():
                target[fund] = target.get(fund, Decimal("0")) + amount
    return out


def kpi_period(sel: Selection):
    """(totals, categories, months) for the KPI period, and the same for the
    year before (None in the All years view or when there is no such year)."""
    yv = sel.year_view
    if sel.kpi_key == ALL_YEARS:
        return combined(yv, sorted(yv.totals)), None
    now = combined(yv, [sel.kpi_key])
    before = combined(yv, [sel.kpi_key - 1]) if (sel.kpi_key - 1) in yv.totals else None
    return now, before


def kpi_keys(sel: Selection) -> list:
    yv = sel.year_view
    return sorted(yv.totals) if sel.kpi_key == ALL_YEARS else [sel.kpi_key]


def spending_frame(sel: Selection) -> pd.DataFrame:
    """Spending per bar: housing and non-housing, each split into the part
    from earning (the monthly budget) and the part paid from funds.
    Columns: label, part, amount, share (of the bar's total)."""
    rows = []
    for key, label in zip(sel.keys, sel.labels):
        t = sel.view.totals[key]
        n = sel.scale(key)
        total = t.regular_spending + t.paid_from_funds
        parts = ((HOUSING, t.housing), (HOUSING_FROM_FUNDS, t.house_from_funds),
                 (NON_HOUSING, t.non_housing), (NON_HOUSING_FROM_FUNDS, t.fund_paid))
        for part, amount in parts:
            if part in (HOUSING_FROM_FUNDS, NON_HOUSING_FROM_FUNDS) and not amount:
                continue
            rows.append({
                "label": label, "part": part, "amount": per_month(amount, n),
                "share": share(amount, total) or 0.0,
            })
    return pd.DataFrame(rows, columns=["label", "part", "amount", "share"])


def category_frame(sel: Selection, first: list[str]) -> pd.DataFrame:
    """Non-housing spending from earning per category: the regular (monthly
    budget) part only, so it adds up to the non-housing part of the Regular
    spending card. Spending paid from funds (a car bought from Medium-term) is
    left out, so one big purchase can't change every category's %; it shows
    in the first spending chart and on the category cards.

    All years: one row per (category, year). One year: one row per category
    for the whole year, with the change versus the year before.
    Columns: category, group, amount, share (of that group's non-housing
    spending from earning), change (fraction vs year before; None = no year
    before; ``NEW`` = nothing in that category the year before).
    """
    rows = []
    prev = None
    if sel.kpi_key == ALL_YEARS:
        groups = [(str(k), combined_split(sel.view, [k])[0], sel.scale(k)) for k in sel.keys]
    else:
        (_, _, months), before = kpi_period(sel)
        groups = [(str(sel.kpi_key), combined_split(sel.year_view, [sel.kpi_key])[0],
                   months if sel.average else 1)]
        if before is not None:
            prev = (combined_split(sel.year_view, [sel.kpi_key - 1])[0],
                    before[2] if sel.average else 1)
    if sel.kpi_key == ALL_YEARS:
        # All years: fixed order (the % differs by year, so no single ranking).
        names = category_order(
            (c for _, reg, _ in groups for c, a in reg.items() if a), first)
    else:
        # One year: most to least, Others last.
        totals: dict[str, Decimal] = {}
        for _, reg, _ in groups:
            for c, a in reg.items():
                totals[c] = totals.get(c, Decimal("0")) + a
        by_size = sorted((c for c, a in totals.items() if a),
                         key=lambda c: (-totals[c], c.lower()))
        names = category_order(by_size, [c for c in by_size if c != OTHERS_CATEGORY])
    for group, reg, n in groups:
        total = sum(reg.values(), Decimal("0"))
        for cat in names:
            amount = reg.get(cat, Decimal("0"))
            change = None
            if prev is not None:
                old = per_month(prev[0].get(cat, Decimal("0")), prev[1])
                change = (per_month(amount, n) - old) / old if old else (NEW if amount else None)
            rows.append({
                "category": cat, "group": group, "amount": per_month(amount, n),
                "share": share(amount, total) or 0.0, "change": change,
            })
    return pd.DataFrame(rows, columns=["category", "group", "amount", "share", "change"])


def dollar_frame(sel: Selection, fund_order: list[str]) -> pd.DataFrame:
    """Where each dollar of Total cash went, per bar: part, share of Total cash.

    Parts: Housing, Non-housing, each fund's saving, then what is left
    ("Not split yet") when spending + saving is below Total cash.
    """
    rows = []
    for key, label in zip(sel.keys, sel.labels):
        t = sel.view.totals[key]
        cash = t.total_cash
        if not cash:
            continue
        n = sel.scale(key)
        parts = [(HOUSING, t.housing), (NON_HOUSING, t.non_housing)]
        funds = [f for f in fund_order if f in t.saved_by_fund]
        funds += sorted(f for f in t.saved_by_fund if f not in funds)
        parts += [(f, t.saved_by_fund[f]) for f in funds]
        left = cash - sum((a for _, a in parts), Decimal("0"))
        if left > Decimal("0.005"):
            parts.append((NOT_SPLIT, left))
        for part, amount in parts:
            rows.append({"label": label, "part": part, "share": share(amount, cash),
                         "amount": per_month(amount, n)})
    return pd.DataFrame(rows, columns=["label", "part", "share", "amount"])


def saving_total_frame(sel: Selection) -> pd.DataFrame:
    """Total saved from earning per bar: label, amount, share of Total cash."""
    rows = []
    for key, label in zip(sel.keys, sel.labels):
        t = sel.view.totals[key]
        if not t.total_cash:
            continue
        rows.append({"label": label, "amount": per_month(t.fund_saving, sel.scale(key)),
                     "share": share(t.fund_saving, t.total_cash) or 0.0})
    return pd.DataFrame(rows, columns=["label", "amount", "share"])


def saving_trend_frame(sel: Selection, *long_term_funds: str) -> pd.DataFrame:
    """Earning, regular spending and monthly saving ($) with two saving rates
    per bar.

    saving_rate = fund saving / earning. long_term_rate = deposits into the
    long-term funds (Medium-term and Long-term types) / earning. Deposits only: withdrawals are shown
    as a note (see ``withdrawn``), never taken off a rate.
    """
    rows = []
    for key, label in zip(sel.keys, sel.labels):
        t = sel.view.totals[key]
        n = sel.scale(key)
        rows.append({
            "label": label,
            "earning": per_month(t.earning, n),
            "spending": per_month(t.regular_spending, n),
            "saving": per_month(t.fund_saving, n),
            "saving_rate": share(t.fund_saving, t.earning),
            "long_term_rate": share(long_term_saving(t, *long_term_funds), t.earning),
        })
    return pd.DataFrame(rows, columns=["label", "earning", "spending", "saving",
                                       "saving_rate", "long_term_rate"])


def withdrawn(sel: Selection, *funds: str) -> Decimal:
    """Everything taken from ``funds`` in the KPI period: withdrawals plus moves
    into House or Loans out (minus moves back); other fund transfers are not
    counted. The same rule as Home's "Spent from funds"."""
    (now, _, _), _ = kpi_period(sel)
    return sum((now.withdrawals_by_fund.get(f, Decimal("0"))
                + now.spent_moves_by_fund.get(f, Decimal("0")) for f in dict.fromkeys(funds)),
               Decimal("0"))


FUND_TABLE_COLUMNS = ["Fund", "Deposits", "Withdrawals", "Net change"]


def fund_table_frame(sel: Selection, leave_out: Iterable[str],
                     order: list[str]) -> pd.DataFrame:
    """Per saving fund in the KPI period, with the Current Saving rule:
    Deposits = every deposit into the fund (saved from earning, one-time
    income, money other people put in, opening balances) + moved in from
    another saving fund - moved out to another saving fund. Withdrawals = spending
    paid from the fund, the Emergency fund for short months, trips, and money
    moved into House or Loans out (minus moves back). Net change = deposits -
    withdrawals; over all years, Net change = the
    fund's balance. ``leave_out``: funds that are not savings (House, Loans
    out)."""
    (now, _, _), _ = kpi_period(sel)
    skip = set(leave_out)
    names = [f for f in dict.fromkeys(
        list(order) + sorted({*now.saved_by_fund, *now.direct_income_by_fund,
                              *now.transfers_by_fund, *now.spent_moves_by_fund,
                              *now.other_deposits_by_fund,
                              *now.withdrawals_by_fund}))
        if f not in skip]
    rows = []
    for fund in names:
        deposits = (now.saved_by_fund.get(fund, Decimal("0"))
                    + now.direct_income_by_fund.get(fund, Decimal("0"))
                    + now.transfers_by_fund.get(fund, Decimal("0")))
        taken = (now.withdrawals_by_fund.get(fund, Decimal("0"))
                 + now.spent_moves_by_fund.get(fund, Decimal("0")))
        deposits += now.other_deposits_by_fund.get(fund, Decimal("0"))
        if not (deposits or taken):
            continue
        rows.append([fund, float(deposits), float(taken), float(deposits - taken)])
    return pd.DataFrame(rows, columns=FUND_TABLE_COLUMNS)


def not_split_months(facts: MonthFacts, house_fund: str, years) -> pd.DataFrame:
    """Months whose Total cash is not fully spent or split into funds.

    Columns: month (date), total_cash, spending, saved, gap (cash - spending -
    saved; below 0 = split more than the month had). Months inside ``years``
    only; rounding below 5 cents is ignored.
    """
    view = totals_by_period(facts, house_fund, _month)
    rows = []
    for month in sorted(view.totals):
        if month.year not in years:
            continue
        t = view.totals[month]
        gap = t.not_split
        if abs(gap) <= TOLERANCE:
            continue
        rows.append({"month": month, "total_cash": float(t.total_cash),
                     "spending": float(t.regular_spending),
                     "saved": float(t.fund_saving), "gap": float(gap)})
    return pd.DataFrame(rows, columns=["month", "total_cash", "spending", "saved", "gap"])


MONTHLY_EARNING = "Monthly earning"
ONE_TIME = "One-time, straight to a fund"
PAYER_NOT_SET = "(not set)"


def income_frame(facts: MonthFacts, sel: Selection) -> pd.DataFrame:
    """Income by source, payer and bar: label, source, payer, type, recurring,
    amount. Payer is "(not set)" for rows without one."""
    keyed = {k: lbl for k, lbl in zip(sel.keys, sel.labels)}
    rows = []
    for month, source, excluded, regular, amount, *rest in facts.income:
        key = month.year if sel.kpi_key == ALL_YEARS else month
        if key not in keyed:
            continue
        payer = rest[0] if rest else None
        rows.append({"label": keyed[key], "source": source or "(no source)",
                     "payer": payer or PAYER_NOT_SET,
                     "type": ONE_TIME if excluded else MONTHLY_EARNING,
                     "recurring": bool(regular), "amount": float(amount or 0)})
    columns = ["label", "source", "payer", "type", "recurring"]
    df = pd.DataFrame(rows, columns=[*columns, "amount"])
    return df.groupby(columns, as_index=False, sort=False)["amount"].sum()


def category_month_frame(sel: Selection, rows: pd.DataFrame, first: list[str]) -> pd.DataFrame:
    """Chart 1 "by category" (Stage 6b): the regular spending of each bar (a
    month, or a year in All years) by category, Housing first, from earning
    only. Columns: label, category, amount, share (of that bar's regular
    spending). ``rows`` = month, category, is_housing, amount (the mart)."""
    if rows is None or rows.empty:
        return pd.DataFrame(columns=["label", "category", "amount", "share"])
    rows = rows.copy()
    rows["month"] = pd.to_datetime(rows["month"]).dt.date
    by_month = sel.kpi_key != ALL_YEARS
    rows["key"] = rows["month"] if by_month else rows["month"].map(lambda m: m.year)
    label_of = dict(zip(sel.keys, sel.labels))
    rows = rows[rows["key"].isin(label_of)]
    if rows.empty:
        return pd.DataFrame(columns=["label", "category", "amount", "share"])
    grouped = rows.groupby(["key", "category"], as_index=False)["amount"].sum()
    housing = set(rows.loc[rows["is_housing"].astype(bool), "category"])
    order = list(housing) + category_order(
        (c for c in grouped["category"] if c not in housing), first)
    out = []
    for key in sel.keys:
        part = grouped[grouped["key"] == key]
        total = sum((Decimal(str(a)) for a in part["amount"]), Decimal("0"))
        n = sel.scale(key)
        for cat in order:
            amount = sum((Decimal(str(a)) for a in part.loc[part["category"] == cat, "amount"]),
                         Decimal("0"))
            if amount:
                out.append({"label": label_of[key], "category": cat,
                            "amount": float(amount) / n,
                            "share": float(amount / total) if total else 0.0})
    return pd.DataFrame(out, columns=["label", "category", "amount", "share"])
