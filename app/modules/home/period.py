"""Year / month / view picker at the top of the Home page."""
import calendar
import datetime as dt

import streamlit as st  # type: ignore

from backend.cash_flow_backend import fetch_years

VIEWS = ("Cash flow", "Fund transfers", "Account transfers")
ALL_YEARS = "All years"
WHOLE_YEAR = "Whole year"


def period_range(year, month_name: str, years: list[int]):
    """(start, end, label) of the choice; end is the first day after it.
    "All years" runs from the first to the last year with records."""
    if year == ALL_YEARS:
        return dt.date(min(years), 1, 1), dt.date(max(years) + 1, 1, 1), "all years"
    if month_name == WHOLE_YEAR:
        return dt.date(year, 1, 1), dt.date(year + 1, 1, 1), str(year)
    month = list(calendar.month_name).index(month_name)
    end = dt.date(year + (month == 12), month % 12 + 1, 1)
    return dt.date(year, month, 1), end, f"{month_name} {year}"


def period_picker():
    """Returns (start, end, label, view); end is the first day after the period."""
    years = fetch_years() or [dt.date.today().year]
    c1, c2, c3 = st.columns([1, 1, 2])
    # The newest year stays the default; "All years" sits above it.
    year = c1.selectbox("Year", [ALL_YEARS, *years], index=1,
                        help="All years: every record since the start, all funds together.")
    month_name = c2.selectbox("Month", [WHOLE_YEAR, *calendar.month_name[1:]], index=0,
                              disabled=year == ALL_YEARS)
    view = c3.radio("Show", VIEWS, horizontal=True)
    return *period_range(year, month_name, years), view
