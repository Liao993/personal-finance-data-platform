"""Expense Source Checklist: which card statements are entered, month by month.

One row per payment method, one column per month (2 earlier months, the
chosen month and 1 later month). Tick a cell once that month's statement is
entered; the tick is stored in expense_source_checklist. The last row,
"Monthly saving split", is automatic: Done once Monthly Saving Calculation
saved that month's "saved from YYYY MM" deposits. Click a cell's row count to
list its rows below the grid (read-only; fix rows in Admin > Expenses).
"""
from __future__ import annotations

from decimal import Decimal

import streamlit as st  # type: ignore

from backend.checklist_backend import (
    ChecklistError,
    fetch_card_rows,
    fetch_card_totals,
    fetch_payment_methods,
    fetch_split_months,
    fetch_ticks,
    set_tick,
)
from modules.expense_checklist.months import (
    add_months,
    cell_summary,
    first_of_month,
    local_today,
    month_label,
    money,
    months_around,
    split_status,
)

st.set_page_config(page_title="Expense Source Checklist", page_icon="✅", layout="wide")

SELECTED_KEY = "checklist_selected_cell"
ERROR_KEY = "checklist_tick_error"
# A tick waiting for its confirm click: (pm_id, month, payment method name).
PENDING_KEY = "checklist_pending_tick"
TICK_WARNING = "Tick a card's month only when every record on its statement is entered."
NOTE_CSS = """
<style>
[class*="st-key-checklist_notes"] p, [class*="st-key-checklist_notes"] li {
    font-size: 1.15rem; }
[class*="st-key-checklist_confirm"] p { font-size: 1.15rem; }
</style>
"""
ADMIN_PAGE = "pages/13_Admin.py"
# How far back the month picker goes.
PICKER_MONTHS_BACK = 24


def _tick_key(pm_id: int, month) -> str:
    return f"checklist_tick_{pm_id}_{month.isoformat()}"


def _write_tick(pm_id: int, month, ticked: bool) -> None:
    """Store the tick, or put the box back if the write fails."""
    key = _tick_key(pm_id, month)
    try:
        set_tick(pm_id, month, ticked)
        st.session_state[key] = ticked
    except ChecklistError as error:
        st.session_state[key] = not ticked
        st.session_state[ERROR_KEY] = f"Could not save the tick: {error}"


def _save_tick(pm_id: int, month, name: str) -> None:
    """Checkbox callback. Unticking saves at once. Ticking waits for one
    confirm click under the warning (_confirm_box), so a card is never ticked
    by accident while some of its rows are still missing."""
    key = _tick_key(pm_id, month)
    if st.session_state.get(key):
        st.session_state[key] = False
        st.session_state[PENDING_KEY] = (pm_id, month, name)
    else:
        st.session_state.pop(PENDING_KEY, None)
        _write_tick(pm_id, month, False)


def _confirm_tick() -> None:
    pending = st.session_state.pop(PENDING_KEY, None)
    if pending:
        _write_tick(pending[0], pending[1], True)


def _cancel_tick() -> None:
    st.session_state.pop(PENDING_KEY, None)


def _confirm_box(totals) -> None:
    """Red warning + confirm for the tick waiting in PENDING_KEY."""
    pending = st.session_state.get(PENDING_KEY)
    if not pending:
        return
    _, month, name = pending
    n_rows, amount = totals.get((name, month), (0, Decimal("0")))
    with st.container(key="checklist_confirm"):
        st.error(
            f"**{TICK_WARNING}** Not just one or two rows: all of them.\n\n"
            f"**{name} · {month.strftime('%B %Y')}**: {cell_summary(n_rows, amount)} "
            "entered so far. Does that match the statement?",
            icon=":material/warning:",
        )
        yes, no, _ = st.columns([2, 1, 3])
        yes.button("Yes, every record is entered: tick it", type="primary",
                   on_click=_confirm_tick, key="checklist_confirm_yes")
        no.button("Cancel", on_click=_cancel_tick, key="checklist_confirm_no")


def _select(method: str, month) -> None:
    current = st.session_state.get(SELECTED_KEY)
    # A second click on the same cell closes the list.
    st.session_state[SELECTED_KEY] = None if current == (method, month) else (method, month)


def _month_picker():
    this_month = first_of_month(local_today())
    choices = [add_months(this_month, n) for n in range(1, -PICKER_MONTHS_BACK - 1, -1)]
    return st.selectbox(
        "Months around",
        choices,
        index=1,  # this month
        format_func=lambda m: m.strftime("%B %Y") + (" (this month)" if m == this_month else ""),
        help="Shows 2 months before this one and 1 month after.",
    )


def _grid(methods, months, totals, ticks, split_months, this_month) -> None:
    widths = [2] + [3] * len(months)

    header = st.columns(widths, vertical_alignment="bottom")
    header[0].markdown("**Payment method**")
    for col, month in zip(header[1:], months):
        ticked = sum(1 for pm_id, _ in methods if (pm_id, month) in ticks)
        title = month_label(month) + (" · this month" if month == this_month else "")
        col.markdown(f"**{title}**")
        col.caption(f"{ticked} of {len(methods)} ticked")
    st.markdown("<hr style='margin:0.2rem 0'>", unsafe_allow_html=True)

    selected = st.session_state.get(SELECTED_KEY)
    for pm_id, name in methods:
        row = st.columns(widths, vertical_alignment="center")
        row[0].markdown(name)
        for col, month in zip(row[1:], months):
            n_rows, amount = totals.get((name, month), (0, Decimal("0")))
            key = _tick_key(pm_id, month)
            if key not in st.session_state:
                st.session_state[key] = (pm_id, month) in ticks
            with col:
                inner = st.columns([1, 3], vertical_alignment="center")
                inner[0].checkbox(
                    "Entered",
                    key=key,
                    on_change=_save_tick,
                    args=(pm_id, month, name),
                    label_visibility="collapsed",
                    help=TICK_WARNING,
                )
                inner[1].button(
                    cell_summary(n_rows, amount),
                    key=f"checklist_cell_{pm_id}_{month.isoformat()}",
                    on_click=_select,
                    args=(name, month),
                    type="secondary" if selected == (name, month) else "tertiary",
                    help="Show these rows below the grid.",
                )

    st.markdown("<hr style='margin:0.2rem 0'>", unsafe_allow_html=True)
    row = st.columns(widths, vertical_alignment="center")
    row[0].markdown("**Monthly saving split**")
    row[0].caption("Automatic")
    for col, month in zip(row[1:], months):
        status = split_status(month, split_months)
        icon = ":material/check_circle:" if status == "Done" else ":material/radio_button_unchecked:"
        color = "green" if status == "Done" else "gray"
        col.markdown(f":{color}[{icon} **{status}**]")


def _selected_rows(methods, months) -> None:
    selected = st.session_state.get(SELECTED_KEY)
    names = {name for _, name in methods}
    if not selected or selected[0] not in names or selected[1] not in months:
        st.caption("Click a cell's row count to list its rows here.")
        return
    method, month = selected
    st.subheader(f"{method} · {month.strftime('%B %Y')}")
    try:
        rows = fetch_card_rows(method, month)
    except ChecklistError as error:
        st.error(f"Could not read the rows: {error}")
        return
    if rows.empty:
        st.info("No rows for this card in this month yet.")
    else:
        total = sum((Decimal(v) for v in rows["Amount"]), Decimal("0"))
        st.caption(f"{len(rows)} rows · {money(total)} · read-only")
        rows["Amount"] = rows["Amount"].map(lambda v: money(Decimal(v)))
        rows = rows.fillna("")
        st.dataframe(rows, hide_index=True, width="stretch")
    st.page_link(
        ADMIN_PAGE,
        label="To fix a row, open Admin > Expenses",
        icon=":material/edit:",
    )


def checklist_page() -> None:
    st.title("Expense Source Checklist")
    st.markdown(NOTE_CSS, unsafe_allow_html=True)
    with st.container(key="checklist_notes"):
        st.error(
            f"**{TICK_WARNING}** Not when only one or two are.",
            icon=":material/warning:",
        )
        st.markdown(
            "- Statements arrive on different dates, so tick each card's month on its own.\n"
            "- Ticking asks you to confirm once.\n"
            "- The row count beside each tick is read live from the expense table "
            "(house rows are left out). Click it to list the rows below the grid."
        )

    if st.session_state.get(ERROR_KEY):
        st.error(st.session_state.pop(ERROR_KEY))

    this_month = first_of_month(local_today())
    anchor = _month_picker()
    months = months_around(anchor)

    try:
        methods = fetch_payment_methods(months)
        totals = fetch_card_totals(months)
        ticks = fetch_ticks(months)
        split_months = fetch_split_months(months)
    except ChecklistError as error:
        st.error(f"Could not load the checklist: {error}")
        return

    if not methods:
        st.info("No payment methods yet. Add them in Admin > Categories & accounts.")
        return

    _confirm_box(totals)
    with st.container(border=True):
        _grid(methods, months, totals, ticks, split_months, this_month)
    st.write("")
    _selected_rows(methods, months)


if __name__ == "__main__":
    checklist_page()
