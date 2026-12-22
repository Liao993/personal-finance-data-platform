"""Turn the period's totals into the links of the homepage cash-flow chart.

No database and no Streamlit here, so the rules can be unit tested.

The chart reads left to right:

    Monthly income ─┬─► Regular spending ─────────────► Housing / Non-housing
                    └─► Monthly saving ───────────────► funds
    Investment ───────► Direct to fund (investment) ──► funds
    Other money ──────► Direct to fund (other money) ─► funds
                        Taken from earlier savings ───► funds
    funds ──► Kept in funds      (what stayed saved this period)
          └─► Spent from funds   (fund withdrawals: real spending)

Only income counted monthly (monthly earning, any source: salary, tax
return, monthly interest...) pays regular spending and makes the monthly
saving. Income marked exclude from monthly is one-time and goes straight to
a fund: "Investment" when its source is ticked as an investment return (Admin >
income sources), otherwise
"Other money".

Fund transfers (one fund to another) and account transfers (Transfer In /
Out, the real bank moves that count for TFSA/RRSP room) move money that is
already saved, so they are not spending and not income. They get their own
views (see ``transfer_links``). The one exception: money moved into the
house fund (a big house cost paid from savings) is spending. The backend
adds it to the source fund's withdrawals, so it shows as "Spent from funds".
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

ZERO = Decimal("0")
CENT = Decimal("0.01")

# Deposit groups: what kind of money came in.
INCOME_GROUP = "Monthly income"
INVESTMENT_GROUP = "Investment"
PEOPLE_GROUP = "Other money"
DEPOSIT_GROUPS = (INCOME_GROUP, INVESTMENT_GROUP, PEOPLE_GROUP)
# Income sources that are investment returns (shared rule).
from utils.money_rules import INVESTMENT_SOURCES  # noqa: E402

# Fixed node names (fund and spending-group names come from the data).
REGULAR_SPENDING = "Regular spending"
MONTHLY_SAVING = "Monthly saving"
NOT_SPLIT = "Saving not yet split into funds"
SPENT_FROM_FUNDS = "Spent from funds (fund withdrawal)"
KEPT_IN_FUNDS = "Kept in funds"
FROM_EARLIER = "Taken from earlier savings"

# What each link means; the chart colours links by this.
INCOME, INVESTMENT, SPENDING, SAVING, WITHDRAWAL, KEPT = (
    "income", "investment", "spending", "saving", "withdrawal", "kept",
)


def direct_to_fund(group: str) -> str:
    """Middle step for a deposit that goes straight into a fund."""
    return f"Direct to fund ({group.lower()})"


def deposit_group(source: str | None, excluded: bool = False,
                  investment_sources=INVESTMENT_SOURCES) -> str:
    """Deposit group of an income row.

    Income counted monthly is "Monthly income", whatever its source. Income
    marked exclude from monthly is "Investment" when its source is an
    investment return (ticked "Investment" in Admin's income sources; the
    backend passes that list), otherwise "Other money" (with money from people).
    """
    if not excluded:
        return INCOME_GROUP
    return INVESTMENT_GROUP if source in investment_sources else PEOPLE_GROUP


@dataclass
class CashFlowTotals:
    """Money in one period. Every amount is positive."""

    # Income counted in the monthly saving, by deposit group.
    counted_income: dict[str, Decimal] = field(default_factory=dict)
    # Income excluded from monthly (goes straight to a fund), by deposit group.
    excluded_income: dict[str, Decimal] = field(default_factory=dict)
    # Regular spending: Housing (monthly house transfer) and Non-housing.
    regular_spending: dict[str, Decimal] = field(default_factory=dict)
    # 'saved from ...' deposits written by Monthly Saving Calculation.
    saved_by_fund: dict[str, Decimal] = field(default_factory=dict)
    # Deposits linked to income excluded from the monthly calculation.
    direct_income_by_fund: dict[str, Decimal] = field(default_factory=dict)
    # The same deposits by (deposit group, fund). A fund amount missing here
    # is drawn as other money (not monthly).
    direct_income_by_group_fund: dict[tuple[str, str], Decimal] = field(default_factory=dict)
    # Any other deposit (money from people, ...), not a fund transfer.
    other_deposits_by_fund: dict[str, Decimal] = field(default_factory=dict)
    # Withdrawals that are real spending (not fund transfers).
    withdrawals_by_fund: dict[str, Decimal] = field(default_factory=dict)

    @property
    def monthly_income(self) -> Decimal:
        """All income counted monthly: what Monthly Saving Calculation uses."""
        return sum(self.counted_income.values(), ZERO)


@dataclass(frozen=True)
class Link:
    source: str
    target: str
    value: Decimal
    kind: str


def _positive(amounts: dict[str, Decimal]) -> dict[str, Decimal]:
    return {k: v for k, v in amounts.items() if v >= CENT}


def total_regular_spending(totals: CashFlowTotals) -> Decimal:
    return sum(totals.regular_spending.values(), ZERO)


def monthly_saving(totals: CashFlowTotals) -> Decimal:
    """Income minus regular spending: what Monthly Saving Calculation splits."""
    return totals.monthly_income - total_regular_spending(totals)


def deposits_by_group(totals: CashFlowTotals) -> dict[str, Decimal]:
    """Everything that came in, by deposit group (in the groups' order)."""
    people = sum(totals.other_deposits_by_fund.values(), ZERO)
    out = {}
    for group in DEPOSIT_GROUPS:
        amount = (totals.counted_income.get(group, ZERO)
                  + totals.excluded_income.get(group, ZERO)
                  + (people if group == PEOPLE_GROUP else ZERO))
        if amount >= CENT:
            out[group] = amount
    return out


def other_deposits(totals: CashFlowTotals) -> dict[str, Decimal]:
    """Deposits outside the monthly saving, per fund: excluded income plus
    any other deposit (not a fund transfer)."""
    merged: dict[str, Decimal] = {}
    for amounts in (totals.direct_income_by_fund, totals.other_deposits_by_fund):
        for fund, amount in amounts.items():
            merged[fund] = merged.get(fund, ZERO) + amount
    return _positive(merged)


def overspent(totals: CashFlowTotals) -> Decimal:
    """Regular spending above income counted monthly (0 if none)."""
    return max(-monthly_saving(totals), ZERO)


def extra_split(totals: CashFlowTotals) -> Decimal:
    """'saved from' deposits above income − spending (0 if none)."""
    split = sum(_positive(totals.saved_by_fund).values(), ZERO)
    return max(split - max(monthly_saving(totals), ZERO), ZERO)


def cash_flow_links(totals: CashFlowTotals) -> list[Link]:
    links: list[Link] = []

    def add(source, target, value, kind):
        if value < CENT:
            return
        for i, l in enumerate(links):  # one link per pair: add up repeats
            if (l.source, l.target, l.kind) == (source, target, kind):
                links[i] = Link(source, target, l.value + value, kind)
                return
        links.append(Link(source, target, value, kind))

    # 1. Income counted monthly pays regular spending; the rest is monthly
    #    saving. Each deposit group keeps its own flow (shared out in
    #    proportion when more than one group is counted monthly).
    spending = total_regular_spending(totals)
    saving = monthly_saving(totals)
    income = totals.monthly_income
    paid = min(spending, income)
    counted = [(g, a) for g in DEPOSIT_GROUPS
               if (a := totals.counted_income.get(g, ZERO)) >= CENT]
    paid_left, saved_left = paid, max(saving, ZERO)
    for i, (group, amount) in enumerate(counted):
        if i == len(counted) - 1:
            to_spending, to_saving = paid_left, saved_left
        else:
            to_spending = (paid * amount / income).quantize(CENT)
            to_saving = (max(saving, ZERO) * amount / income).quantize(CENT)
        add(group, REGULAR_SPENDING, to_spending, SPENDING)
        add(group, MONTHLY_SAVING, to_saving, SAVING)
        paid_left -= to_spending
        saved_left -= to_saving
    # Spending above income was paid from money already saved; the page
    # says so in words (see overspent()).

    # 2. Income excluded from monthly and money from people go straight to
    #    a fund, from their own deposit group.
    #    Each passes a named middle step, "Direct to fund (...)".
    def straight(group, fund, amount):
        kind = INVESTMENT if group == INVESTMENT_GROUP else INCOME
        add(group, direct_to_fund(group), amount, kind)
        add(direct_to_fund(group), fund, amount, kind)

    covered: dict[str, Decimal] = {}
    for (group, fund), amount in sorted(totals.direct_income_by_group_fund.items()):
        straight(group, fund, amount)
        covered[fund] = covered.get(fund, ZERO) + amount
    for fund, amount in sorted(totals.direct_income_by_fund.items()):
        straight(PEOPLE_GROUP, fund, amount - covered.get(fund, ZERO))
    for fund, amount in sorted(totals.other_deposits_by_fund.items()):
        straight(PEOPLE_GROUP, fund, amount)

    fund_names = (
        set(totals.saved_by_fund) | set(totals.direct_income_by_fund)
        | set(totals.other_deposits_by_fund) | set(totals.withdrawals_by_fund)
    )
    for group, amount in sorted(_positive(totals.regular_spending).items()):
        # A spending group shares a column with the funds; keep names apart.
        node = f"{group} (spending)" if group in fund_names else group
        add(REGULAR_SPENDING, node, amount, SPENDING)

    # 3. Monthly saving is split into funds (the 'saved from' deposits).
    saved = _positive(totals.saved_by_fund)
    split_total = sum(saved.values(), ZERO)
    for fund, amount in saved.items():
        add(MONTHLY_SAVING, fund, amount, SAVING)
    gap = max(saving, ZERO) - split_total
    add(MONTHLY_SAVING, NOT_SPLIT, gap, SAVING)
    # Splitting more than income − spending also uses money already saved;
    # the page says so in words (see extra_split()).

    # 4. Each fund: what was spent from it, and what it kept.
    funds = (
        set(saved)
        | set(_positive(totals.direct_income_by_fund))
        | set(_positive(totals.other_deposits_by_fund))
        | set(_positive(totals.withdrawals_by_fund))
    )
    for fund in sorted(funds):
        inflow = (
            saved.get(fund, ZERO)
            + totals.direct_income_by_fund.get(fund, ZERO)
            + totals.other_deposits_by_fund.get(fund, ZERO)
        )
        spent = totals.withdrawals_by_fund.get(fund, ZERO)
        add(fund, SPENT_FROM_FUNDS, spent, WITHDRAWAL)
        add(fund, KEPT_IN_FUNDS, inflow - spent, KEPT)
        add(FROM_EARLIER, fund, spent - inflow, WITHDRAWAL)

    return links


def transfer_links(moves: list[tuple[str, str, Decimal]],
                   spent_into=None) -> list[Link]:
    """Fund-to-fund or account-to-account moves, summed per pair.

    Each name gets a 'from' and a 'to' node so a move between the same two
    places in both directions still draws left to right. A move into
    ``spent_into`` (the house and loans funds; one name or several) is
    spending, not saving: it is drawn as a
    withdrawal (red).
    """
    if spent_into is None:
        spent = set()
    elif isinstance(spent_into, str):
        spent = {spent_into}
    else:
        spent = set(spent_into)
    totals: dict[tuple[str, str], Decimal] = {}
    for source, target, amount in moves:
        if source == target:
            continue
        key = (source, target)
        totals[key] = totals.get(key, ZERO) + abs(amount)
    return [
        Link(f"{source} ", f" {target}", value,
             WITHDRAWAL if target in spent else SAVING)
        for (source, target), value in sorted(totals.items())
        if value >= CENT
    ]
