"""Check that every AI Chat number equals the number its page shows.

Run by `./dev.sh chat-check` / `./prod.sh chat-check`; read-only. For all
years, each year and each of the last 12 months it works out the numbers the
way the pages do (their own Python code on the marts) and asks the semantic
layer for the same ones. It prints which metric and period differ and by how
much, never the amounts themselves.
"""
from __future__ import annotations

import datetime as dt
import logging
import sys
from decimal import Decimal

from backend.cash_flow_backend import fetch_cash_flow, fetch_years
from backend.historical_backend import fetch_month_facts
from backend.trip_backend import fetch_trip_list, fetch_trip_rows
from modules.cash_flow.flows import (
    INVESTMENT_GROUP,
    KEPT_IN_FUNDS,
    PEOPLE_GROUP,
    SPENT_FROM_FUNDS,
    cash_flow_links,
    deposits_by_group,
    monthly_saving,
    total_regular_spending,
)
from modules.current_saving.component.Pivot_Table import LABEL_COLUMN, build_pivot_table
from modules.historical.view_data import ALL_YEARS as EVERY_YEAR
from modules.historical.view_data import (
    combined,
    combined_split,
    fund_table_frame,
    select,
)
from modules.money_chat.answer import Reader
from modules.money_chat.knowledge import all_cards
from modules.money_chat.question import ALL_YEARS, Period, month_period, year_period
from modules.money_chat.semantic import get_semantic_layer
from modules.money_chat.short_sql import get_builder
from modules.money_chat.worked import gaps
from modules.traveling_stats.middle_layer.trip_summary import trip_kpis, trips_by_year
from utils import money_rules as rules
from utils.funds import (
    LONG_TERM_TYPES,
    SPENT_INTO_TYPES,
    funds_of_types,
    get_fund_settings,
    get_funds,
)
from utils.marts import read_mart

CENT = Decimal("0.01")
ZERO = Decimal(0)


def historical_numbers(facts, period: Period) -> dict:
    """{(metric, filter name or None): amount} as Historical Stats shows them."""
    funds, settings = get_funds(), get_fund_settings()
    monthly = period.start is not None and period.start.month == period.end.month
    year = EVERY_YEAR if period.start is None else period.start.year
    sel = select(facts, funds.house, year, average=False, loans_fund=funds.loans)
    view = sel.view if monthly else sel.year_view
    keys = [period.start] if monthly else (sorted(view.totals) if year == EVERY_YEAR else [year])
    t, categories, months = combined(view, keys)
    regular, paid = combined_split(view, keys)
    long_term = funds_of_types(settings, LONG_TERM_TYPES)
    out = {
        "monthly_earning": t.earning, "one_time_income": t.one_time_income,
        "emergency_cover": t.drawdown, "total_cash": t.total_cash,
        "regular_spending": t.regular_spending, "non_housing_spending": t.non_housing,
        "paid_from_funds": t.paid_from_funds,
        "total_spending": t.regular_spending + t.paid_from_funds,
        "housing_spending": t.housing + t.house_from_funds,
        "category_spending": t.non_housing + t.fund_paid,
        "monthly_saving": t.fund_saving, "long_term_saving": rules.long_term_saving(t, *long_term),
        "saving_rate": rules.share(t.fund_saving, t.earning),
        "long_term_saving_rate": rules.share(rules.long_term_saving(t, *long_term), t.earning),
        "retirement_saving": rules.retirement_total(t, funds_of_types(settings, ("long_term",))),
        "not_split_yet": t.not_split, "months_with_data": months,
    }
    out = {(name, None): value for name, value in out.items()}
    for name, amounts in (("category_spending", categories), ("non_housing_spending", regular),
                          ("non_housing_from_funds", paid), ("monthly_saving", t.saved_by_fund)):
        out |= {(name, key): amount for key, amount in amounts.items()}
    if not monthly:  # the page has this table per year only
        table = fund_table_frame(sel, [*funds_of_types(settings, SPENT_INTO_TYPES),
                                       *funds.spent_into], [])
        for fund, deposits, withdrawals, net in table.itertuples(index=False):
            out |= {("fund_deposits", fund): deposits, ("fund_withdrawals", fund): withdrawals,
                    ("fund_net_change", fund): net}
        for column, name in (("Deposits", "fund_deposits"), ("Withdrawals", "fund_withdrawals"),
                             ("Net change", "fund_net_change")):
            out[(name, None)] = table[column].sum()
    return out


def home_numbers(period: Period) -> dict:
    """The same for Home's cash flow."""
    years = fetch_years()
    start = period.start or dt.date(min(years), 1, 1)
    end = (period.end or dt.date(max(years), 12, 31)) + dt.timedelta(days=1)
    totals, _, _ = fetch_cash_flow(start, end)
    links, groups = cash_flow_links(totals), deposits_by_group(totals)
    income = totals.monthly_income
    out = {
        ("investment_income", None): groups.get(INVESTMENT_GROUP, ZERO),
        ("other_money", None): groups.get(PEOPLE_GROUP, ZERO),
        ("all_deposits", None): sum(groups.values(), ZERO),
        ("earning_minus_spending", None): monthly_saving(totals),
        ("spending_rate", None): total_regular_spending(totals) / income if income else None,
    }
    for name, target in (("spent_from_funds", SPENT_FROM_FUNDS), ("kept_in_funds", KEPT_IN_FUNDS)):
        by_fund = {link.source: link.value for link in links if link.target == target}
        out[(name, None)] = sum(by_fund.values(), ZERO)
        out |= {(name, fund): amount for fund, amount in by_fund.items()}
    return out


def travel_numbers() -> dict:
    """{(metric, trip or year): amount} of the Travel page."""
    out = {}
    for year, trips in trips_by_year(fetch_trip_list()).items():
        total = 0.0
        for trip in trips:
            k = trip_kpis(fetch_trip_rows(trip))
            total += k["total"]
            out |= {("travel_spending", trip): k["total"], ("travel_paid_by_me", trip): k["me"],
                    ("travel_paid_by_others", trip): k["others"]}
        out |= {("travel_spending", year): total, ("trip_count", year): len(trips)}
    return out


def balance_numbers() -> dict:
    """The Total column of Current Saving Status."""
    rows = read_mart("SELECT fund AS fund_category, account_name, balance AS amount "
                     "FROM {schema}.mart_current_saving_balances")
    table = build_pivot_table(rows).set_index(LABEL_COLUMN)["Total"]
    loans = [label for label in table.index[list(table.index).index("Total") + 1:]]
    out = {("savings_balance", None): table["Total"],
           ("loans_out_balance", None): sum((table[label] for label in loans), ZERO)}
    return out | {("savings_balance", fund): table[fund] for fund in table.index
                  if fund != "Total" and fund not in loans}


class Checker:
    def __init__(self):
        self.layer = get_semantic_layer()
        self.checked, self.differences = 0, []

    def compare(self, wanted: dict, period: Period) -> None:
        """Ask for every wanted number; the ones with a name as one list."""
        reader = Reader(self.layer)
        totals = [m for m, key in wanted if key is None]
        found = {(m, None): v for m, v in reader.values(totals, {}, period).items()} if totals else {}
        for metric in {m for m, key in wanted if key is not None}:
            names = {str(key) for m, key in wanted if m == metric and key is not None}
            by = "year" if all(n.isdigit() for n in names) else next(
                d for d in ("trip", "category", "fund")
                if d in self.layer.metrics[metric].dimensions)
            df = reader.frame([metric], {}, period, by)
            for group, value in zip(df["group"], df[metric]):
                if group is None:  # rows that belong to another metric
                    continue
                key = group.year if by == "year" else group
                if value or (metric, key) in wanted:
                    found[(metric, key)] = value
        for key in {**wanted, **found}:
            self._compare_one(key, wanted.get(key), found.get(key), period)

    def _compare_one(self, key, page, chat, period) -> None:
        self.checked += 1
        gap = abs(Decimal(str(page or 0)) - Decimal(str(chat or 0)))
        if gap >= CENT / 2 or (gap >= Decimal("0.00005") and "rate" in key[0]):
            name = key[0] + (f" / {key[1]}" if key[1] is not None else "")
            self.differences.append(f"{name}, {period.label}: differs by {gap:,.4f}")


def periods(facts) -> list[Period]:
    months = sorted({row[0] for rows in vars(facts).values() for row in rows})
    years = sorted({m.year for m in months})
    return [ALL_YEARS, *map(year_period, years),
            *(month_period(m.year, m.month) for m in months[-12:])]


def check_examples(check: Checker, when: list[Period]) -> tuple[int, list[str]]:
    """Every worked example must add up: (lines checked, the ones that don't)."""
    checked, wrong = 0, []
    metrics = check.layer.metrics
    for card in all_cards(metrics):
        if not card.sum:
            continue
        for period in when if metrics[card.result].has_period else [Period("today")]:
            found = gaps(card, Reader(check.layer).values(card.metrics, {}, period))
            checked += len(found)
            if any(abs(gap) >= CENT / 2 for gap in found):
                wrong.append(f"{card.title}, {period.label}: the lines do not add up")
    return checked, wrong


def check_short_sql(check: Checker, when: list[Period]) -> tuple[int, list[str]]:
    """The short query under "How was this worked out?" gives the number itself."""
    checked, wrong = 0, []
    for metric in check.layer.metrics.values():
        for period in when if metric.has_period else [Period("today")]:
            built = get_builder().build([metric.name], period, sum_of=metric.sum_of)
            found = read_mart(built.sql.replace("{", "{{").replace("}", "}}"))
            wanted = Reader(check.layer).values([metric.name], {}, period)[metric.name]
            checked += 1
            if found is None or abs(float(found[metric.name][0] or 0) - float(wanted or 0)) >= 0.00005:
                wrong.append(f"{metric.name}, {period.label}: the short query gives another number")
    return checked, wrong


def main() -> int:
    logging.getLogger("streamlit").setLevel(logging.ERROR)
    facts = fetch_month_facts()
    if facts is None:
        print("The report views could not be read. Run ./dev.sh dbt (or ./prod.sh dbt).")
        return 1
    check = Checker()
    for period in periods(facts):
        check.compare(historical_numbers(facts, period) | home_numbers(period), period)
    travel = travel_numbers()
    check.compare({k: v for k, v in travel.items() if isinstance(k[1], str)}, ALL_YEARS)
    check.compare({k: v for k, v in travel.items() if isinstance(k[1], int)}, ALL_YEARS)
    check.compare(balance_numbers(), Period("today"))
    for line in check.differences:
        print("DIFFERENT  " + line)
    print(f"{check.checked - len(check.differences)} of {check.checked} chat numbers equal "
          "the number on their page.")
    checked, wrong = check_examples(check, periods(facts))
    for line in wrong:
        print("DIFFERENT  " + line)
    print(f"{checked - len(wrong)} of {checked} worked examples add up.")
    short, wrong_short = check_short_sql(check, periods(facts))
    for line in wrong_short:
        print("DIFFERENT  " + line)
    print(f"{short - len(wrong_short)} of {short} short queries give the same number.")
    return 1 if check.differences or wrong or wrong_short else 0


if __name__ == "__main__":
    sys.exit(main())
