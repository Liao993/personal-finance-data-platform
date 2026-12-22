"""Shared pieces of the Admin record tabs: filter form, results table,
change preview. Each tab works the same way:

1. Filter: one row per field (field, condition, value), then Apply filters
   (nothing loads before that).
2. Summary: count and total of the filtered records, group by, download.
3. Records: sort, download, click a row.
4. Edit the row, preview the change, confirm. Or delete it, with a confirm.
"""
from __future__ import annotations

from datetime import date, timedelta
import hashlib
import re
from typing import Callable

import pandas as pd  # type: ignore
import streamlit as st  # type: ignore

from backend.record_filters import AMOUNT_OPERATORS, LIST_OPERATORS, TEXT_OPERATORS
from modules.record_editor.grouping import NO_GROUP, Grouping, group_rows

ANY = "Any"


# Every filter row uses the same three columns, so a condition always sits
# between its own field and its own value.
ROW_WIDTHS = [2, 2, 6]


def _row(label: str, condition, help: str | None = None):
    """Start a filter row: the field name, then its condition. ``condition``
    is fixed text, or (choices, widget key) for a drop-down. Returns the
    picked condition and the column for the value."""
    col_field, col_condition, col_value = st.columns(ROW_WIDTHS, vertical_alignment="center")
    col_field.markdown(f"**{label}**", help=help)
    if isinstance(condition, str):
        col_condition.markdown(condition)
        return condition, col_value
    choices, key = condition
    picked = col_condition.selectbox(f"{label}: condition", choices, key=f"{key}_op",
                                     label_visibility="collapsed")
    return picked, col_value


def filter_form(key: str, render: Callable[[], dict], days: int = 365,
                years: list[int] | None = None) -> dict | None:
    """Draw section 1, the filters; return the last applied filters or None.

    The Period row sits above the form so that picking a period fills the
    dates at once (widgets inside a form only update on Apply).
    """
    with st.expander("**1. Filter** · choose which records to show", expanded=True):
        period_select(key, days, years)
        with st.form(f"{key}_filter_form"):
            for column, title in zip(st.columns(ROW_WIDTHS), ["Field", "Condition", "Value"]):
                column.caption(title)
            values = render()
            applied = st.form_submit_button("Apply filters", type="primary")
    if applied:
        st.session_state[f"{key}_applied_filters"] = values
        # A new search starts without a selected row or pending action.
        refresh(key, clear_selection=True)
    filters = st.session_state.get(f"{key}_applied_filters")
    if filters is not None:
        st.markdown("**Showing:** " + _plain(" · ".join(active_filters(filters))))
    return filters


def active_filters(filters: dict) -> list[str]:
    """The filters that are on, in words: ["All dates", "Category is not Gas"]."""
    start, end = filters.get("date_from"), filters.get("date_to")
    if start and end:
        dates = f"{start} to {end}"
    elif start or end:
        dates = f"from {start}" if start else f"up to {end}"
    else:
        dates = "All dates"
    return [dates] + [text for name, text in filters.items() if name.endswith("_text") and text]


def _plain(text: str) -> str:
    """Typed text shown as typed, not as Markdown."""
    return re.sub(r"([\\`*_{}\[\]<>#$~|:])", r"\\\1", text)


def refresh(key: str, clear_selection: bool = False) -> None:
    """Clear pending actions; after a save or delete also the clicked row
    (the list may have changed). The applied filters stay."""
    suffixes = ["pending_update", "pending_delete"]
    if clear_selection:
        suffixes += ["selected"]
        # A new table widget key drops the clicked row.
        st.session_state[f"{key}_results_version"] = st.session_state.get(f"{key}_results_version", 0) + 1
    for suffix in suffixes:
        st.session_state.pop(f"{key}_{suffix}", None)


def order_labels(sort_by: str) -> dict[str, bool]:
    """The two directions of a sort, default first: label -> descending?
    Dates and amounts start newest / largest first, text starts A to Z."""
    if sort_by == "Date":
        return {"Newest first": True, "Oldest first": False}
    if sort_by == "Amount":
        return {"Largest first": True, "Smallest first": False}
    return {"A to Z": False, "Z to A": True}


def sort_picker(key: str, options: list[str]) -> dict:
    """"Sort by" and direction, outside the filter form so the table
    reorders at once. Ties keep the newest record first."""
    col1, col2, _ = st.columns([1, 1, 2])
    with col1:
        sort_by = st.selectbox("Sort by", options, key=f"{key}_sort_by")
    with col2:
        labels = order_labels(sort_by)
        # One direction per sort column, so switching back keeps your choice.
        order = st.radio("Order", list(labels), horizontal=True,
                         key=f"{key}_sort_order_{sort_by}",
                         help="Empty values are always listed last.")
    return {"sort_by": sort_by, "sort_desc": labels[order]}


DATE_RANGE = "Date range"
ALL_DATES = "All dates"


def default_dates(days: int, today: date | None = None) -> tuple[date, date]:
    """The starting range: the last ``days`` days up to today."""
    today = today or date.today()
    return today - timedelta(days=days), today


def period_dates(choice, date_from: date | None, date_to: date | None) -> dict:
    """From/To for a Period choice: a date range (the given dates), all dates
    (both blank = no limit), or one calendar year."""
    if choice == ALL_DATES:
        return {"date_from": None, "date_to": None}
    if isinstance(choice, int):
        return {"date_from": date(choice, 1, 1), "date_to": date(choice, 12, 31)}
    return {"date_from": date_from, "date_to": date_to}


def _fill_dates(key: str, days: int) -> None:
    """Period changed: write its dates into the From and To boxes."""
    choice = st.session_state[f"{key}_period"]
    dates = period_dates(choice, *default_dates(days))
    st.session_state[f"{key}_from"] = dates["date_from"]
    st.session_state[f"{key}_to"] = dates["date_to"]


def period_select(key: str, days: int = 365, years: list[int] | None = None) -> None:
    """Period picker: fills From/To with a year, all dates (blank) or the
    default range. The dates stay editable for any custom range.

    ``years``: the years to offer, latest first (default: years with records).
    """
    if years is None:
        from backend.financial_editor_backend import fetch_record_years
        years = fetch_record_years()
    if f"{key}_from" not in st.session_state:
        st.session_state[f"{key}_from"], st.session_state[f"{key}_to"] = default_dates(days)
    _, col = _row("Period", "fills in the dates",
                  help=f"Date range = the last {days} days. You can still change "
                       "both dates below.")
    col.selectbox("Period", [DATE_RANGE, ALL_DATES, *years], key=f"{key}_period",
                  on_change=_fill_dates, args=(key, days), label_visibility="collapsed")


def date_range(key: str) -> dict:
    """The dates row (inside the filter form). Blank = no limit."""
    _, col = _row("Date", "from / to",
                  help="Blank start = from the first record. Blank end = up to the latest.")
    col1, col2 = col.columns(2)
    date_from = col1.date_input("Date from", key=f"{key}_from", format="YYYY-MM-DD",
                                label_visibility="collapsed")
    date_to = col2.date_input("Date to", key=f"{key}_to", format="YYYY-MM-DD",
                              label_visibility="collapsed")
    return {"date_from": date_from or None, "date_to": date_to or None}


def text_filter(label: str, name: str, key: str) -> dict:
    """A text box with contains / does not contain / is / is not."""
    operator, col = _row(label, (TEXT_OPERATORS, key))
    text = col.text_input(label, key=key, placeholder="Any text", label_visibility="collapsed")
    return {name: text, f"{name}_op": operator,
            f"{name}_text": f"{label} {operator} {text.strip()}" if text.strip() else ""}


def list_filter(label: str, name: str, key: str, options: list[str],
                placeholder: str = "Any", help: str | None = None) -> dict:
    """A pick list with is / is not."""
    operator, col = _row(label, (LIST_OPERATORS, key), help)
    values = col.multiselect(label, options, key=key, placeholder=placeholder,
                             label_visibility="collapsed")
    return {name: values, f"{name}_op": operator,
            f"{name}_text": f"{label} {operator} {' or '.join(values)}" if values else ""}


def amount_range(key: str) -> dict:
    operator, col = _row("Amount", (AMOUNT_OPERATORS, f"{key}_amount"),
                         help="From and to, minus signs ignored. 0 in the second box = no limit.")
    col1, col2 = col.columns(2)
    amount_min = col1.number_input("Amount from", min_value=0.0, value=0.0, step=1.0,
                                   format="%.2f", key=f"{key}_amount_min",
                                   label_visibility="collapsed")
    amount_max = col2.number_input("Amount to (0 = no limit)", min_value=0.0, value=0.0,
                                   step=1.0, format="%.2f", key=f"{key}_amount_max",
                                   label_visibility="collapsed")
    text = ""
    if amount_min or amount_max:
        top = f"${amount_max:,.2f}" if amount_max else "no limit"
        text = f"Amount {operator} ${amount_min:,.2f} and {top}"
    return {"amount_min": amount_min or None, "amount_max": amount_max or None,
            "amount_op": operator, "amount_text": text}


def id_filter(key: str) -> dict:
    _, col = _row("Record ID", "is", help="0 = any record.")
    value = int(col.number_input("Record ID (0 = any)", min_value=0, step=1, value=0,
                                 key=f"{key}_id", label_visibility="collapsed"))
    return {"id": value or None, "id_text": f"Record ID is {value}" if value else ""}


def yes_no(label: str, name: str, key: str, yes: str = "Yes", no: str = "No",
           help: str | None = None) -> dict:
    """A three-way filter: Any / yes / no -> None / True / False."""
    _, col = _row(label, "is", help)
    choice = col.selectbox(label, [ANY, yes, no], key=key, label_visibility="collapsed")
    return {name: None if choice == ANY else choice == yes,
            f"{name}_text": "" if choice == ANY else f"{label} is {choice}"}


def with_none(options: list[str]) -> list[str]:
    """Pick-list options plus '(none)' to find empty values."""
    return list(options) + ["(none)"]


def csv_bytes(df: pd.DataFrame) -> bytes:
    """CSV that Excel also opens with the right accents (UTF-8 with BOM)."""
    return df.to_csv(index=False).encode("utf-8-sig")


def csv_name(name: str, filters: dict, grouped_by: list[str] | None = None) -> str:
    """Such as expenses_2026-01-01_to_2026-12-31_by_category_month.csv."""
    parts = [name]
    if filters.get("date_from") or filters.get("date_to"):
        parts.append(f"{filters.get('date_from') or 'start'}_to_{filters.get('date_to') or 'latest'}")
    else:
        parts.append("all_dates")
    if grouped_by:
        parts.append("by_" + "_".join(g.lower().replace(" ", "_") for g in grouped_by))
    return "_".join(parts) + ".csv"


def summary_section(df: pd.DataFrame, key: str, name: str, filters: dict, grouping: Grouping,
                    total_label: str = "total") -> None:
    """Section 2: count and total, and totals by one or two fields with
    their own download. ``name`` starts the downloaded file's name."""
    with st.container(border=True):
        st.markdown("**2. Summary** · totals of the records shown")
        total = pd.to_numeric(df["amount"], errors="coerce").fillna(0).sum()
        st.markdown(f"**{len(df)} records** · {total_label} **\\${total:,.2f}**")
        col1, col2, _ = st.columns([1, 1, 2])
        fields = list(grouping.fields)
        first = col1.selectbox("Group by", [NO_GROUP, *fields], key=f"{key}_group_1",
                               help="Click a column title in the table to sort it.")
        second = col2.selectbox("Then by", [NO_GROUP, *fields], key=f"{key}_group_2",
                                disabled=first == NO_GROUP)
        if first == NO_GROUP:
            return
        by = [first] if second in (NO_GROUP, first) else [first, second]
        table = group_rows(df, by, grouping)
        st.dataframe(table, hide_index=True, use_container_width=True, column_config={
            **{c: st.column_config.NumberColumn(format="dollar") for c in grouping.money_columns},
            "% of total": st.column_config.NumberColumn(format="%.2f%%"),
        })
        if grouping.split and "Fund" in by:
            st.caption("An expense paid from two funds counts each part under its own fund, "
                       "so it is one record in both groups.")
        st.download_button(f"Download this summary ({len(table)} rows, CSV)", csv_bytes(table),
                           file_name=csv_name(name, filters, by), mime="text/csv",
                           key=f"{key}_download_grouped")


# Column titles of the records tables: the same words as the filters.
COLUMN_LABELS = {
    "id": "ID", "transaction_id": "ID", "date": "Date", "items": "Items",
    "category": "Category", "source_notes": "Notes", "notes": "Notes", "trip": "Trip",
    "target_fund_category": "Fund", "fund_category": "Fund", "paid_by": "Paid by",
    "traveling_category": "Traveling category", "payment_method": "Payment method",
    "split_fund_category_1": "Second fund", "linked_transactions": "Linked transactions",
    "payer": "Payer", "source": "Source", "regular": "Regular income",
    "deposit_account": "Deposit account", "linked_transaction_id": "Linked transaction",
    "account_name": "Account", "transaction_type": "Type",
    "transfer_to_account": "Transfer to account", "fund_transfer": "Fund-to-fund movement",
    "linked_to": "Linked to",
}


def records_table(df: pd.DataFrame, key: str, id_column: str, name: str, filters: dict,
                  labels: dict[str, str] | None = None) -> dict | None:
    """Section 3's table and download; return the clicked row. ``labels``:
    titles that differ per tab (on top of COLUMN_LABELS)."""
    st.caption("Click a row to edit or delete it.")
    # A new set of rows (other filters, or a row saved or deleted) gets a
    # fresh table, so a row clicked in the old list is never carried over.
    version = st.session_state.get(f"{key}_results_version", 0)
    widget_key = f"{key}_results_{version}_{results_signature(df, id_column)}"
    titles = {**COLUMN_LABELS, **(labels or {})}
    event = st.dataframe(
        df, hide_index=True, use_container_width=True,
        on_select="rerun", selection_mode="single-row", key=widget_key,
        column_config={
            **{c: titles[c] for c in df.columns if c in titles},
            "amount": st.column_config.NumberColumn("Amount", format="dollar"),
            "split_amount_1": st.column_config.NumberColumn("Second fund amount",
                                                            format="dollar"),
        },
    )
    st.download_button(f"Download these {len(df)} records (CSV)", csv_bytes(df),
                       file_name=csv_name(name, filters), mime="text/csv",
                       key=f"{key}_download")
    position = selected_position(event.selection.rows if event is not None else [], len(df))
    if position is None:
        return None
    row = df.iloc[position].to_dict()
    # A different row cancels the previous row's pending action.
    selected = st.session_state.get(f"{key}_selected")
    if selected != row[id_column]:
        refresh(key)
        st.session_state[f"{key}_selected"] = row[id_column]
    return row


def result_sections() -> tuple:
    """Places for sections 2 and 3. The sort (in 3) is read before the
    records load, and the summary (2) is drawn after."""
    summary, records = st.container(), st.container(border=True)
    records.markdown("**3. Records** · sort, download, or click one to change it")
    return summary, records


def results_signature(df: pd.DataFrame, id_column: str) -> str:
    """Short fingerprint of the listed row ids, in order."""
    ids = ",".join(str(v) for v in df[id_column].tolist()) if id_column in df.columns else str(len(df))
    return hashlib.md5(ids.encode()).hexdigest()[:10]


def selected_position(rows, row_count: int) -> int | None:
    """The clicked row's position, or None when nothing valid is selected
    (for example a selection left over from a longer list)."""
    if not rows:
        return None
    position = rows[0]
    return position if 0 <= position < row_count else None


def preview_changes(title: str, before: dict, after: dict) -> bool:
    """Show changed fields only. Returns True if anything changed."""
    st.markdown(f"**{title}**")
    rows = []
    for field in after:
        old, new = before.get(field), after.get(field)
        if _norm(old) != _norm(new):
            rows.append({"Field": field, "Current": _text(old), "After save": _text(new)})
    if rows:
        st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
        return True
    st.info("No changes.")
    return False


def _text(value) -> str:
    return "" if value is None or (isinstance(value, float) and pd.isna(value)) else str(value)


def _norm(value) -> str:
    """Compare as text so 12.5 == Decimal('12.50') and NaN == None."""
    text = _text(value).strip()
    try:
        return f"{float(text):.2f}"
    except ValueError:
        pass
    try:
        return str(pd.to_datetime(text).date())
    except (ValueError, TypeError):
        return text


def confirm_buttons(key: str, label: str) -> tuple[bool, bool]:
    col1, col2 = st.columns(2)
    with col1:
        ok = st.button(label, type="primary", key=f"{key}_confirm")
    with col2:
        cancel = st.button("Cancel", key=f"{key}_cancel")
    return ok, cancel
