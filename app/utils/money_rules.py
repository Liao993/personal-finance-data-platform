"""The money rules every report shares: one place, so pages cannot disagree.

Home (cash-flow chart), Historical Stats, Traveling Stats and the Monthly
Saving spending table all read these rules. They query the raw tables
(income, expense, transactions), not the dbt view.

Money in
- **Monthly earning**: income counted monthly (exclude_from_monthly = FALSE),
  whatever its source (salary, tax return, cash back, monthly interest...).
  It pays regular spending and makes the monthly saving. Every % on the
  Historical cards is a % of monthly earning.
- **One-time income**: income ticked "exclude from monthly" (a stock gain,
  a bonus you bank...). It is paid straight into a fund. The owner decides
  by hand: money that becomes part of the month's budget is earning, money
  moved straight to a fund and never spent is one-time. Investment sources
  (ticked "Investment" in Admin > Income sources) only name the kind of
  one-time income.
- **Drawdown**: Emergency Funds withdrawals that no expense is linked to,
  including the "saved from YYYY MM - adjustment" withdrawals the database
  writes when a month's saving goes below 0. That money went back to the
  monthly budget.
- **Total cash** = monthly earning + drawdown (no one-time income). The
  "where each dollar went" chart is 100% of Total cash.

Money out
- **Regular spending** = housing + non-housing (the monthly budget).
  - **Housing** is the full monthly transfer to the house bank account: the
    "saved from" deposit into the house fund. The Google Sheet house rows
    never count here; they stay on the House Expenses page.
  - **Non-housing** is every expense that counts in the monthly saving: no
    fund-withdrawal expense, no house row and never the Traveling category
    (database function expense_counts_in_monthly_saving).
- **Paid from funds**: expenses paid by a fund withdrawal (a car repair from
  Medium-term), not Traveling, not from the house fund; plus money moved by
  fund transfer into the house fund (a big house cost paid from savings),
  minus money moved back out of it. Full rules: MONEY_RULES.md.
  Not regular spending, but it is spending: category cards and the category
  chart add it to the category.
- **Fund saving** = the "saved from" deposits into every fund except the
  house fund. Saving rate = fund saving / monthly earning.
- **Long-term saving** = Retirement + Medium-term "saved from" deposits.
  Withdrawals are never taken off it: money taken from Medium-term may have
  been saved in an earlier year. The Historical page shows the period's
  Medium-term withdrawals as a note instead (same rule as Home's "Spent from
  funds": every withdrawal that is not a fund transfer).
- Money people send into a fund (a deposit with no income row) is not mine,
  so it is left out on both sides on Historical. Home shows it as
  "Other money".

Travel
- Traveling is never regular spending; trips are paid from a fund.
- Historical Stats leaves travel spending out completely: for that page the
  money ends when it is saved into the travel fund. Trips are on Traveling
  Spending Stats.
- Me vs others on a trip comes from the fund each expense was withdrawn from
  (``others_paid_sql``, see utils/travel_paid_by.py).

No database and no Streamlit here: only constants, SQL fragments and pure
functions, so the rules can be unit tested.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Iterable, Mapping

from utils.expense_rules import TRAVEL_CATEGORY
from utils.travel_paid_by import others_paid_sql

ZERO = Decimal("0")

__all__ = [
    "TRAVEL_CATEGORY", "others_paid_sql", "INVESTMENT_SOURCES", "HOUSING",
    "NON_HOUSING", "FROM_FUNDS", "HOUSING_FROM_FUNDS", "NON_HOUSING_FROM_FUNDS", "is_investment", "regular_spending_sql",
    "PeriodTotals", "total_cash", "share", "category_order",
    "money_check", "MoneyCheck", "long_term_saving",
]

# Income sources that are investment returns. Only a label: whether income
# is earning or one-time comes from the "exclude from monthly" tick.
# The app reads the sources ticked "Investment" in Admin > Income sources
# (table income_sources); this is the starting list the migration ticked,
# used as the default where no list is passed.
INVESTMENT_SOURCES = ("Interest Earning", "Capital Gain", "Investment", "Dividend")

# The two parts of regular spending, and spending paid from a fund.
HOUSING = "Housing"
NON_HOUSING = "Non-housing"
FROM_FUNDS = "Paid from funds"
HOUSING_FROM_FUNDS = "Housing from funds"
NON_HOUSING_FROM_FUNDS = "Non-housing from funds"

# Expense category for the catch-all bar; drawn last in category charts.
OTHERS_CATEGORY = "Others"

# Rounding tolerance when checking that a month adds up (seed splits are a
# cent off).
TOLERANCE = Decimal("0.05")


def is_investment(source: str | None, investment_sources=INVESTMENT_SOURCES) -> bool:
    return source in investment_sources


def regular_spending_sql(expense_alias: str = "e") -> str:
    """SQL condition: this expense counts as non-housing regular spending.

    Uses the database function the saving triggers use, so the reports and
    the automatic saving adjustment follow the same rule.
    """
    e = expense_alias
    return (
        f"expense_counts_in_monthly_saving({e}.exclude_from_monthly, "
        f"{e}.category, {e}.house_category)"
    )


@dataclass
class PeriodTotals:
    """Money in one period (a month, a year, all years). Amounts are positive."""

    monthly_income: Decimal = ZERO          # monthly earning
    drawdown: Decimal = ZERO
    one_time_income: Decimal = ZERO
    housing: Decimal = ZERO
    non_housing: Decimal = ZERO
    # Non-housing expenses paid by a fund withdrawal (not Traveling).
    fund_paid: Decimal = ZERO
    # Fund transfers into the house fund (big house costs paid from savings).
    house_from_funds: Decimal = ZERO
    # The same, per fund the money was moved from.
    house_from_by_fund: dict[str, Decimal] = field(default_factory=dict)
    # Fund transfers between saving funds, per fund: + moved in, - moved out
    # (the Current Saving rule: a move out lowers the deposits, it is not a
    # withdrawal).
    transfers_by_fund: dict[str, Decimal] = field(default_factory=dict)
    # The same moves per (from fund, to fund) pair, so a card can say where
    # the money came from.
    transfer_pairs: dict[tuple[str, str], Decimal] = field(default_factory=dict)
    # Moved into House (spending) or Loans out (money lent) per source fund,
    # minus moves back: counted as taken out of the fund.
    spent_moves_by_fund: dict[str, Decimal] = field(default_factory=dict)
    # Deposits with no income row (other people's money, opening balances):
    # in a fund's balance, never in my money in.
    other_deposits_by_fund: dict[str, Decimal] = field(default_factory=dict)
    # "saved from" deposits per fund, house fund left out (that is housing).
    saved_by_fund: dict[str, Decimal] = field(default_factory=dict)
    # One-time income paid straight into a fund, per fund.
    direct_income_by_fund: dict[str, Decimal] = field(default_factory=dict)
    # Every withdrawal per fund (fund transfers left out).
    withdrawals_by_fund: dict[str, Decimal] = field(default_factory=dict)

    @property
    def earning(self) -> Decimal:
        return self.monthly_income

    @property
    def total_cash(self) -> Decimal:
        return total_cash(self.monthly_income, self.drawdown)

    @property
    def regular_spending(self) -> Decimal:
        return self.housing + self.non_housing

    @property
    def paid_from_funds(self) -> Decimal:
        return self.fund_paid + self.house_from_funds

    @property
    def one_time_saved(self) -> Decimal:
        return sum(self.direct_income_by_fund.values(), ZERO)

    @property
    def net_added_to_funds(self) -> Decimal:
        """Deposits into my funds minus what was taken out of them (Emergency
        fund and spending paid from funds). Travel spending and money lent
        (Loans out) are not taken off: Historical Stats leaves both out."""
        return (self.fund_saving + self.one_time_saved
                - self.drawdown - self.paid_from_funds)

    @property
    def fund_saving(self) -> Decimal:
        return sum(self.saved_by_fund.values(), ZERO)

    @property
    def not_split(self) -> Decimal:
        """Total cash not yet spent or split into funds (below 0: over-split)."""
        return self.total_cash - self.regular_spending - self.fund_saving

    def add(self, other: "PeriodTotals") -> "PeriodTotals":
        """Add another period's totals into this one (returns self)."""
        for name in ("monthly_income", "drawdown", "one_time_income", "housing",
                     "non_housing", "fund_paid", "house_from_funds"):
            setattr(self, name, getattr(self, name) + getattr(other, name))
        add_amounts(self.saved_by_fund, other.saved_by_fund)
        add_amounts(self.direct_income_by_fund, other.direct_income_by_fund)
        add_amounts(self.withdrawals_by_fund, other.withdrawals_by_fund)
        add_amounts(self.house_from_by_fund, other.house_from_by_fund)
        add_amounts(self.transfers_by_fund, other.transfers_by_fund)
        add_amounts(self.transfer_pairs, other.transfer_pairs)
        add_amounts(self.spent_moves_by_fund, other.spent_moves_by_fund)
        add_amounts(self.other_deposits_by_fund, other.other_deposits_by_fund)
        return self


def moved_in_by_fund(t: PeriodTotals, funds) -> dict[str, Decimal]:
    """Fund transfers between saving funds into ``funds`` from each other fund,
    net: moved in minus moved back out (negative = more moved out). Moves
    between two of ``funds`` cancel out and are left out."""
    group = set(funds)
    out: dict[str, Decimal] = {}
    for (src, dst), amount in t.transfer_pairs.items():
        if dst in group and src not in group:
            add_amounts(out, {src: amount})
        elif src in group and dst not in group:
            add_amounts(out, {dst: -amount})
    return {fund: amount for fund, amount in out.items() if amount}


def retirement_total(t: PeriodTotals, funds) -> Decimal:
    """Retirement card (2026-12-14): saved from earning + one-time income
    paid straight in + net fund transfers in from other saving funds."""
    return (sum((t.saved_by_fund.get(f, ZERO) + t.direct_income_by_fund.get(f, ZERO)
                 for f in funds), ZERO)
            + sum(moved_in_by_fund(t, funds).values(), ZERO))


def total_cash(monthly_income: Decimal, drawdown: Decimal) -> Decimal:
    """Monthly earning + drawdown: the money the month had to spend or save."""
    return monthly_income + drawdown


def long_term_saving(t: PeriodTotals, *funds: str) -> Decimal:
    """Long-term saving = "saved from" deposits into the long-term funds
    (types Medium-term and Long-term, see utils.funds.LONG_TERM_TYPES).
    Deposits only: withdrawals are never taken off."""
    return sum((t.saved_by_fund.get(f, ZERO) for f in dict.fromkeys(funds)), ZERO)


def share(part: Decimal | float, whole: Decimal | float) -> float | None:
    """part / whole as a fraction (0.25 = 25%), None when whole is 0."""
    if not whole:
        return None
    return float(part) / float(whole)


def category_order(
    names: Iterable[str], first: Iterable[str], last: str = OTHERS_CATEGORY,
) -> list[str]:
    """Fixed category order: ``first`` (those present), the rest A-Z, ``last``."""
    names = list(dict.fromkeys(n for n in names if n))
    head = [n for n in first if n in names]
    tail = [last] if last in names else []
    rest = sorted((n for n in names if n not in head and n not in tail), key=str.lower)
    return head + rest + tail


@dataclass(frozen=True)
class CheckLine:
    label: str
    amount: Decimal


@dataclass(frozen=True)
class MoneyCheck:
    """Yearly money in = money out, as one flow: where money came from, then
    where it ended (spent, or kept in your funds).

    Money in has two parts:
    - new money: monthly earning + one-time income + loans repaid
    - taken from your savings: the Emergency fund (short months) + money
      taken from funds to pay spending (moved into House, lent out, ticked
      expenses). It may have been saved this year or years before.
    Spent: housing + non-housing (the monthly budget) + housing / non-housing
    paid from funds + money lent out. Kept: "saved from" deposits + one-time
    income + loans repaid, all put into a fund. Money taken from a fund to
    spend is in and spent, so it never changes the check. not_split = in -
    spent - kept; 0 when every month of the year is split. Travel is left out.
    """

    new_money: list[CheckLine]
    from_savings: list[CheckLine]
    spent: list[CheckLine]
    saved: list[CheckLine]

    @property
    def money_in(self) -> list[CheckLine]:
        return self.new_money + self.from_savings

    @staticmethod
    def total(lines: list[CheckLine]) -> Decimal:
        return sum((l.amount for l in lines), ZERO)

    @property
    def not_split(self) -> Decimal:
        return self.total(self.money_in) - self.total(self.spent) - self.total(self.saved)


def money_check(t: PeriodTotals) -> MoneyCheck:
    new_money = [
        CheckLine("Monthly earning", t.monthly_income),
        CheckLine("One-time income", t.one_time_income),
    ]
    from_savings = [
        CheckLine("From Emergency fund (short months)", t.drawdown),
        CheckLine("From funds: to pay spending", t.paid_from_funds),
    ]
    spent = [
        CheckLine("Housing (monthly transfer)", t.housing),
        CheckLine("Non-housing", t.non_housing),
        CheckLine("Housing paid from funds (moved into House)", t.house_from_funds),
        CheckLine("Non-housing paid from funds (ticked expenses)", t.fund_paid),
    ]
    saved = [
        CheckLine("Saved from monthly earning", t.fund_saving),
        CheckLine("One-time income into funds", t.one_time_saved),
    ]
    return MoneyCheck(new_money, from_savings, spent, saved)


def add_amounts(target: dict[str, Decimal], extra: Mapping[str, Decimal]) -> dict[str, Decimal]:
    """target + extra, per key (returns target)."""
    for key, amount in extra.items():
        target[key] = target.get(key, ZERO) + amount
    return target


# ---------------------------------------------------------------------------
# From monthly facts (as the backend reads them) to totals per period.
# ---------------------------------------------------------------------------

@dataclass
class MonthFacts:
    """Rows read from the raw tables, one row per month and key.

    ``month`` is any value the caller's ``period`` function understands
    (the backend uses datetime.date for the first day of the month).
    """

    # (month, source, exclude_from_monthly, regular, amount[, payer])
    income: list = field(default_factory=list)
    # (month, category, amount): non-housing regular spending
    spending: list = field(default_factory=list)
    # (month, fund, amount): "saved from" deposits, house fund included
    saved: list = field(default_factory=list)
    # (month, fund, source, amount): deposits linked to income (not "saved from")
    direct_income: list = field(default_factory=list)
    # (month, amount): Emergency Funds withdrawals with no linked expense
    drawdown: list = field(default_factory=list)
    # (month, category, fund, amount): expense withdrawals, not Traveling,
    # not from the house fund
    fund_spending: list = field(default_factory=list)
    # (month, fund, amount): every withdrawal (no fund transfers)
    withdrawals: list = field(default_factory=list)
    # (month, from fund, amount): fund transfers into the house fund
    house_from_funds: list = field(default_factory=list)
    # (month, from fund, to fund, amount): every fund transfer pair
    fund_moves: list = field(default_factory=list)
    # (month, fund, amount): deposits with no income row, not "saved from",
    # not a fund transfer (other people's money, opening balances)
    other_deposits: list = field(default_factory=list)


@dataclass
class PeriodView:
    totals: dict = field(default_factory=dict)       # key -> PeriodTotals
    categories: dict = field(default_factory=dict)   # key -> {category: Decimal} regular
    fund_categories: dict = field(default_factory=dict)  # key -> {category: Decimal} from funds
    # key -> {category: {fund: Decimal}}: the same, per fund paid from
    fund_category_funds: dict = field(default_factory=dict)
    months: dict = field(default_factory=dict)       # key -> set of months with data


def _dec(value) -> Decimal:
    return value if isinstance(value, Decimal) else Decimal(str(value or 0))


def totals_by_period(facts: MonthFacts, house_fund: str, period,
                     loans_fund: str | None = None) -> PeriodView:
    """Add the facts up per period key (``period(month)`` -> key).

    ``loans_fund``: the fund holding money owed to me (lent, or paid for a
    friend). Historical leaves it out like travel: moves into or out of it are
    plain fund moves, and it gets no row of its own."""
    view = PeriodView()

    def tot(month) -> PeriodTotals:
        key = period(month)
        view.months.setdefault(key, set()).add(month)
        return view.totals.setdefault(key, PeriodTotals())

    def cat(target: dict, month, category, amount) -> None:
        cats = target.setdefault(period(month), {})
        name = category or OTHERS_CATEGORY
        cats[name] = cats.get(name, ZERO) + amount

    for month, _source, excluded, _regular, amount, *_payer in facts.income:
        t, amount = tot(month), _dec(amount)
        if excluded:
            t.one_time_income += amount
        else:
            t.monthly_income += amount
    for month, category, amount in facts.spending:
        t, amount = tot(month), _dec(amount)
        t.non_housing += amount
        cat(view.categories, month, category, amount)
    for month, fund, amount in facts.saved:
        t, amount = tot(month), _dec(amount)
        if fund == house_fund:
            t.housing += amount
        else:
            add_amounts(t.saved_by_fund, {fund or "(no fund)": amount})
    for month, fund, _source, amount in facts.direct_income:
        add_amounts(tot(month).direct_income_by_fund, {fund or "(no fund)": _dec(amount)})
    for month, amount in facts.drawdown:
        tot(month).drawdown += _dec(amount)
    for month, category, fund, amount in facts.fund_spending:
        t, amount = tot(month), _dec(amount)
        t.fund_paid += amount
        cat(view.fund_categories, month, category, amount)
        by_fund = view.fund_category_funds.setdefault(period(month), {}).setdefault(
            category or OTHERS_CATEGORY, {})
        add_amounts(by_fund, {fund or "(no fund)": amount})
    for month, fund, amount in facts.withdrawals:
        add_amounts(tot(month).withdrawals_by_fund, {fund or "(no fund)": _dec(amount)})
    for month, fund, amount in facts.house_from_funds:
        t, amount = tot(month), _dec(amount)
        t.house_from_funds += amount
        add_amounts(t.house_from_by_fund, {fund or "(no fund)": amount})
    for month, fund, amount in facts.other_deposits:
        add_amounts(tot(month).other_deposits_by_fund, {fund or "(no fund)": _dec(amount)})
    spent_into = {house_fund} - {None, ""}
    not_savings = spent_into | ({loans_fund} - {None, ""})
    for month, src, dst, amount in facts.fund_moves:
        t, amount = tot(month), abs(_dec(amount))
        src, dst = src or "(no fund)", dst or "(no fund)"
        if src == dst:
            continue
        if dst in not_savings and src not in not_savings:
            add_amounts(t.spent_moves_by_fund, {src: amount})
        elif src in not_savings and dst not in not_savings:
            add_amounts(t.spent_moves_by_fund, {dst: -amount})
        elif src not in not_savings and dst not in not_savings:
            add_amounts(t.transfers_by_fund, {src: -amount, dst: amount})
            add_amounts(t.transfer_pairs, {(src, dst): amount})
    return view


def per_month(amount: Decimal | float, months: int) -> float:
    """Average per month (0 months -> the amount itself)."""
    return float(amount) / months if months else float(amount)
