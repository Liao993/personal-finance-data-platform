"""Trip names: Place-MMYYYY, e.g. Vancouver-102026 (October 2026).

The month and year in the name are when the trip happened. They decide the
trip's year and its place in every trip list, not the expense dates: a
Christmas trip crosses into January and a hotel is often paid months early.
"""
from __future__ import annotations

import re
from datetime import date

TRIP_FORMAT_HELP = "Place-MMYYYY, for example Vancouver-102026 (month 10, year 2026)"

_PATTERN = re.compile(r"^(?P<place>\S.*?)-(?P<month>0[1-9]|1[0-2])(?P<year>(19|20)\d{2})$")


def parse_trip(trip) -> tuple[str, int, int] | None:
    """(place, month, year) from 'Place-MMYYYY', else None."""
    if trip is None:
        return None
    match = _PATTERN.match(str(trip).strip())
    if not match:
        return None
    return match["place"], int(match["month"]), int(match["year"])


def trip_name_warning(trip) -> str | None:
    """Message when a trip name does not follow Place-MMYYYY, else None."""
    text = "" if trip is None else str(trip).strip()
    if not text:
        return None
    if parse_trip(text) is None:
        return f'Trip "{text}" does not follow the trip name format {TRIP_FORMAT_HELP}.'
    return None


def trip_month(trip, fallback: date | None = None) -> date | None:
    """First day of the trip's month from its name; else the fallback date's month."""
    parsed = parse_trip(trip)
    if parsed:
        return date(parsed[2], parsed[1], 1)
    if fallback is None:
        return None
    return date(fallback.year, fallback.month, 1)


def sort_trips_latest_first(trips, last_dates: dict | None = None) -> list[str]:
    """Trips latest first by the month in their name. A name without one uses
    its last expense date (last_dates) and goes after named trips of that month."""
    last_dates = last_dates or {}

    def key(trip):
        month = trip_month(trip, last_dates.get(trip))
        named = parse_trip(trip) is not None
        return (month or date.min, named, str(trip))

    unique = list(dict.fromkeys(t for t in trips if t is not None and str(t).strip()))
    return sorted(unique, key=key, reverse=True)
