"""Who paid a travel expense: me or others.

The fund an expense was withdrawn from decides it (plan of 2026-12-06):

- withdrawn from the travel fund (Admin "Trip fund", e.g. Traveling Funds) -> me
- withdrawn from any other fund (e.g. a fund holding a friend's prepaid
  money) -> others
- no withdrawal at all (old trips entered before fund links) -> me

An expense split over two funds is part me, part others. "Others" is only
money that went through my accounts; other people's own spending is not
recorded anywhere.

There is no "paid by" column: the answer is read from the linked withdrawal
rows in `transactions` (expense_id), which the database keeps in step with
the expense.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Iterable

ME = "Me"
OTHERS = "Others"
BOTH = "Me + others"


def others_paid_sql(expense_alias: str = "e") -> str:
    """SQL for the part of one expense paid by others (NUMERIC, 0 if none).

    The travel fund comes from the database function travel_fund_name() (the
    fund ticked "Trip fund" in Admin). Withdrawals from any other fund count as others;
    the result never exceeds the expense amount. No query parameters.
    """
    e = expense_alias
    return (
        f"LEAST({e}.amount, COALESCE(("
        "SELECT SUM(ABS(t.amount)) FROM transactions t "
        f"WHERE t.expense_id = {e}.id AND t.transaction_type = 'Withdrawal' "
        "AND t.fund_category IS DISTINCT FROM travel_fund_name()), 0))"
    )


def split_paid_by(
    amount, withdrawals: Iterable[tuple[str | None, object]], travel_fund: str
) -> tuple[Decimal, Decimal]:
    """(me, others) for one expense, from its linked (fund, amount) withdrawals.

    The same rule as others_paid_sql, in Python (used by tests and tables).
    """
    total = Decimal(str(amount))
    others = sum(
        (abs(Decimal(str(value))) for fund, value in withdrawals if fund != travel_fund),
        Decimal("0"),
    )
    others = min(others, total)
    return total - others, others


def paid_by_label(me, others) -> str:
    """'Me', 'Others' or 'Me + others' for one expense's split."""
    me, others = Decimal(str(me or 0)), Decimal(str(others or 0))
    if others <= 0:
        return ME
    if me <= 0:
        return OTHERS
    return BOTH
