from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")


def to_cents(value) -> Decimal:
    """Money as an exact Decimal in whole cents (the database stores
    NUMERIC(10, 2)). Floats go through repr, so 0.1 + 0.2 -> 0.30."""
    if value is None:
        return Decimal("0.00")
    if isinstance(value, float):
        value = repr(value)
    return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)


ZERO = Decimal("0.00")
HUNDRED = Decimal("100")


@dataclass(frozen=True)
class PlanRow:
    """One fund in the month's split (Admin > Funds)."""
    fund: str
    pct: Decimal
    adjust_order: int


def flex_fund(plan: list[PlanRow]) -> str | None:
    """The first fund in Adjust order that has a % this month: it takes the
    leftover cent (and, in the database, later edits to the month)."""
    with_pct = [r for r in plan if r.pct > 0] or plan
    return min(with_pct, key=lambda r: r.adjust_order).fund if with_pct else None


def split_by_percent(pool, plan: list[PlanRow], overrides: dict | None = None) -> dict[str, Decimal]:
    """Split the month's saving ``pool`` by each fund's %, in whole cents.

    Every fund except the flex fund (Adjust order #1) is rounded once, half
    up; the flex fund gets pool minus the others, so the deposits always add
    up to exactly the pool (MONEY_RULES.md, PR 154 rule). ``overrides`` sets
    an amount by hand for this month (fund -> amount); a hand amount for the
    flex fund is ignored, it always takes the rest.

    A pool of 0 or less saves 0 everywhere (the database then writes the
    Emergency "- adjustment" withdrawal for a short month). Raises ValueError
    when the hand amounts are more than the pool.
    """
    total = to_cents(pool)
    amounts = {row.fund: ZERO for row in plan}
    if not plan or total <= 0:
        return amounts
    flex = flex_fund(plan)
    overrides = {f: to_cents(a) for f, a in (overrides or {}).items()
                 if a is not None and f in amounts and f != flex}
    for row in plan:
        if row.fund == flex:
            continue
        if row.fund in overrides:
            amount = overrides[row.fund]
        else:
            amount = (total * Decimal(row.pct) / HUNDRED).quantize(CENT, rounding=ROUND_HALF_UP)
        if amount < 0:
            raise ValueError(f"{row.fund}: an amount can't be below $0.")
        amounts[row.fund] = amount
    rest = total - sum(amounts.values(), ZERO)
    if rest < 0:
        if overrides:
            raise ValueError(
                f"The amounts you typed are ${-rest:,.2f} more than this month's saving "
                f"(${total:,.2f}). Lower one of them."
            )
        # Rounding alone (a flex fund with a tiny %): take the cents back from
        # the other funds, last Adjust order first.
        for row in sorted(plan, key=lambda r: r.adjust_order, reverse=True):
            if rest >= 0:
                break
            if row.fund == flex:
                continue
            cut = min(-rest, amounts[row.fund])
            amounts[row.fund] -= cut
            rest += cut
    amounts[flex] = rest
    return amounts


def pct_total(plan: list[PlanRow]) -> Decimal:
    return sum((Decimal(r.pct) for r in plan), Decimal("0"))


def plan_from_settings(settings) -> list[PlanRow]:
    """Funds that can take part in the monthly split, in Display order: active,
    not a House or Loans out type, with an Adjust order (Admin > Funds). Each
    starts at its Admin %."""
    from utils.funds import SPENT_INTO_TYPES, _sort_key

    return [
        PlanRow(s.name, Decimal(s.saving_pct or 0), int(s.adjust_order))
        for s in sorted(settings, key=_sort_key)
        if s.is_active and s.fund_type not in SPENT_INTO_TYPES and s.adjust_order is not None
    ]


def check_plan(plan: list[PlanRow]) -> list[str]:
    """Problems that block Save: % must add up to exactly 100, each 0-100."""
    problems = []
    if not plan:
        problems.append("No fund takes part in the split yet: give funds a % and an "
                        "Adjust order in Admin > Categories & accounts > Funds.")
        return problems
    for row in plan:
        if row.pct < 0 or row.pct > HUNDRED:
            problems.append(f"{row.fund}: % must be between 0 and 100.")
    total = pct_total(plan)
    if total != HUNDRED:
        problems.append(f"The % add up to {total:.2f}, not 100.")
    return problems


def effective_pcts(amounts: dict, pool) -> dict:
    """Each fund's actual share of the pool this month, from the amounts it
    was given (not the % typed in): the % shown next to a fund always matches
    its real amount, an Amount by hand included (2026-12-13)."""
    pool = to_cents(pool)
    if pool <= 0:
        return {fund: ZERO for fund in amounts}
    return {fund: (amount * HUNDRED / pool) for fund, amount in amounts.items()}
