"""Tell the user how a save changed an already split month's saving.

Use it around any save of income or expense rows:

    before = saving_before(dates)
    ... save ...
    remember_saving_changes("expense_input", dates, before)
    st.rerun()

and on the next run, where the page shows its success message:

    show_saving_changes("expense_input")

The database already moved the "saved from" deposits; this only reads the
rows before and after and says what moved, for example
"October 2026 is already split: Traveling Funds $420.00 -> $365.00".
"""
from __future__ import annotations

from decimal import Decimal

import streamlit as st  # type: ignore

from backend.saving_check_backend import (
    fetch_month_checks,
    fetch_split_rows,
    month_start,
)
from utils.formatting import money

CENT = Decimal("0.01")
# The split rounds each fund to the cent, so a month can be a few cents off.
ROUNDING = Decimal("0.05")


def _money(value: Decimal) -> str:
    return money(value)


def _label(fund: str, is_adjustment: bool) -> str:
    if is_adjustment:
        return f"{fund} adjustment withdrawal (from earlier savings)"
    return fund


def describe_changes(before: dict, after: dict) -> list[str]:
    """One sentence per split month, from fetch_split_rows() before and after.

    Months that are split neither before nor after are skipped: their saving
    is worked out later on Monthly Saving Calculation.
    """
    notes = []
    for month in sorted(set(before) | set(after)):
        old = before.get(month, {})
        new = after.get(month, {})
        name = month.strftime("%B %Y")
        changes = []
        for key in sorted(set(old) | set(new), key=lambda k: (k[1], k[0] or "")):
            was = old.get(key, Decimal("0"))
            now = new.get(key, Decimal("0"))
            if abs(now - was) >= CENT:
                changes.append(f"{_label(*key)} {_money(was)} -> {_money(now)}")
        if changes:
            notes.append(f"{name} is already split: " + ", ".join(changes) + ".")
        else:
            notes.append(
                f"{name} is already split. Its saving did not change "
                "(this row is not regular income or spending)."
            )
    return notes


def saving_before(dates) -> dict | None:
    """Saving rows of the months these dates fall in, read before a save."""
    return fetch_split_rows(dates)


def remember_saving_changes(scope: str, dates, before: dict | None) -> None:
    """After a save, keep the notes for the page's next run."""
    if before is None:
        return
    after = fetch_split_rows(dates)
    if after is None:
        return
    notes = describe_changes(before, after)
    if notes:
        st.session_state[f"saving_feedback_{scope}"] = notes


def show_saving_changes(scope: str) -> None:
    """Show (once) the notes saved by remember_saving_changes."""
    for note in st.session_state.pop(f"saving_feedback_{scope}", []) or []:
        st.info("💰 " + note)


# ── Monthly Saving page: does every split month add up? ──────────────────

def month_gaps(checks: list[tuple]) -> list[dict]:
    """Split months where income - regular spending is not the saving split."""
    gaps = []
    for month, income, spending, saved in checks:
        should_be = income - spending
        gap = saved - should_be
        if abs(gap) >= ROUNDING:
            gaps.append({
                "Month": month_start(month).strftime("%Y-%m"),
                "Income - regular spending": _money(should_be),
                "Saving split": _money(saved),
                "Difference": _money(gap),
            })
    return gaps


def show_month_check() -> None:
    """Top line of Monthly Saving: a green tick, or the months that are off."""
    checks = fetch_month_checks()
    if checks is None:
        st.caption("Could not check the split months.")
        return
    if not checks:
        st.caption("No month is split yet.")
        return
    gaps = month_gaps(checks)
    if not gaps:
        st.success(
            f"✅ All {len(checks)} split months add up: "
            "saving split = income - regular spending (within 5 cents of rounding)."
        )
        return
    st.warning(
        f"{len(gaps)} of {len(checks)} split months do not add up "
        "(saving split is not income - regular spending):"
    )
    st.dataframe(gaps, hide_index=True, use_container_width=True)
    st.caption(
        "Usually a month split before the automatic adjustment existed, or "
        "income that was never recorded. Rerun Calculation splits that month "
        "again (it replaces a hand-made split)."
    )

