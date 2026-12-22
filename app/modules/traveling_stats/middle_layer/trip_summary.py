"""Numbers for the Traveling Stats page, from fetch_trip_rows (pure pandas)."""
from __future__ import annotations

import pandas as pd

from utils.travel_paid_by import paid_by_label
from utils.trip_names import sort_trips_latest_first, trip_month


def trip_kpis(rows: pd.DataFrame) -> dict:
    """Trip total, me, others and their % of the trip total."""
    total = float(rows["amount"].sum()) if not rows.empty else 0.0
    me = float(rows["paid_by_me"].sum()) if not rows.empty else 0.0
    others = float(rows["paid_by_others"].sum()) if not rows.empty else 0.0
    return {
        "total": total,
        "me": me,
        "others": others,
        "me_pct": me / total * 100 if total else 0.0,
        "others_pct": others / total * 100 if total else 0.0,
    }


def category_breakdown(rows: pd.DataFrame) -> pd.DataFrame:
    """One row per traveling category: me, others, total and % of trip total,
    biggest category first."""
    cols = ["traveling_category", "me", "others", "total", "pct_of_trip"]
    if rows.empty:
        return pd.DataFrame(columns=cols)
    df = rows.assign(traveling_category=rows["traveling_category"].fillna("Others"))
    out = (
        df.groupby("traveling_category", as_index=False)
        .agg(me=("paid_by_me", "sum"), others=("paid_by_others", "sum"), total=("amount", "sum"))
    )
    trip_total = out["total"].sum()
    out["pct_of_trip"] = out["total"] / trip_total * 100 if trip_total else 0.0
    return out.sort_values(["total", "traveling_category"], ascending=[False, True]).reset_index(drop=True)[cols]


def trips_by_year(trips: pd.DataFrame) -> dict[int, list[str]]:
    """{year: [trip, ...]} from fetch_trip_list, latest year and trip first.

    The year and month come from the trip name (Place-MMYYYY), so a trip
    over New Year or a hotel paid months early stays in the trip's year. A
    name without them falls back to the trip's first expense date.
    """
    result: dict[int, list[str]] = {}
    if trips.empty:
        return result
    first = dict(zip(trips["trip"], pd.to_datetime(trips["first_day"]).dt.date))
    last = dict(zip(trips["trip"], pd.to_datetime(trips["last_day"]).dt.date))
    for trip in sort_trips_latest_first(trips["trip"].tolist(), last):
        year = trip_month(trip, first[trip]).year
        result.setdefault(year, []).append(trip)
    return dict(sorted(result.items(), reverse=True))


def trip_table(rows: pd.DataFrame) -> pd.DataFrame:
    """Every expense of the trip with a Paid by column, for the table."""
    if rows.empty:
        return rows
    table = rows.copy()
    table.insert(
        table.columns.get_loc("paid_by_me"), "paid_by",
        [paid_by_label(me, others) for me, others in zip(table["paid_by_me"], table["paid_by_others"])],
    )
    return table
