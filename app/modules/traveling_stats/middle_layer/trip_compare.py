"""Numbers for the Compare trips tab, from fetch_trip_insights (pure pandas).

`rows` always has a `cost` column: what I paid, or the whole trip.
"""
from __future__ import annotations

import pandas as pd

OTHERS = "Others"
MAX_CATEGORIES = 7  # named in the charts; the rest are added up as Others
BOOKED_AHEAD = "Booked ahead"
ON_TRIP = "On the trip"


def with_cost(rows: pd.DataFrame, only_mine: bool) -> pd.DataFrame:
    """Add `cost`, and fold the small categories into Others. The categories
    named are the biggest over all trips, whoever paid, so a category keeps
    its color whatever is picked on the page."""
    totals = rows.groupby("travel_category")["amount"].sum().drop(OTHERS, errors="ignore")
    named = totals.sort_values(ascending=False, kind="stable").index[:MAX_CATEGORIES]
    return rows.assign(
        cost=rows["paid_by_me"] if only_mine else rows["amount"],
        category=rows["travel_category"].where(rows["travel_category"].isin(named), OTHERS),
    )


def category_order(rows: pd.DataFrame) -> list[str]:
    """Categories biggest first over all trips, Others last."""
    totals = rows.groupby("category")["amount"].sum().sort_values(ascending=False, kind="stable")
    names = [name for name in totals.index if name != OTHERS]
    return names + ([OTHERS] if OTHERS in totals.index else [])


def trip_overview(rows: pd.DataFrame) -> pd.DataFrame:
    """One row per trip, latest first: days, total, per day, booked ahead %
    and the category that cost most."""
    out = rows.groupby("trip", as_index=False).agg(
        trip_month=("trip_month", "first"), trip_start=("trip_start", "first"),
        trip_end=("trip_end", "first"), days=("trip_days", "first"), total=("cost", "sum"),
    )
    ahead = rows[rows["paid_when"] == BOOKED_AHEAD].groupby("trip")["cost"].sum()
    out["booked_ahead"] = out["trip"].map(ahead).fillna(0.0)
    out["booked_ahead_pct"] = (out["booked_ahead"] / out["total"].where(out["total"] > 0) * 100).fillna(0.0)
    out["per_day"] = out["total"] / out["days"]
    by_category = rows.groupby(["trip", "category"])["cost"].sum().unstack(fill_value=0.0)
    out["top_category"] = out["trip"].map(by_category.idxmax(axis=1))
    return out.sort_values(["trip_month", "trip_start", "trip"], ascending=False).reset_index(drop=True)


def usual_per_day(overview: pd.DataFrame, trip: str) -> float | None:
    """Cost of all other trips / all their days; None without another trip."""
    others = overview[overview["trip"] != trip]
    return float(others["total"].sum() / others["days"].sum()) if len(others) else None


def per_day_by_category(rows: pd.DataFrame, trip: str) -> pd.DataFrame:
    """Per category: $ per day on this trip and on all other trips together,
    biggest of the two first. Categories at zero on both are left out."""
    is_trip = rows["trip"] == trip
    days = rows.groupby("trip")["trip_days"].first()
    other_days = days.drop(trip).sum()
    out = pd.DataFrame({
        "this_trip": rows[is_trip].groupby("category")["cost"].sum() / days[trip],
        "usual": rows[~is_trip].groupby("category")["cost"].sum() / other_days if other_days else 0.0,
    }).fillna(0.0).astype(float)
    out["difference"] = out["this_trip"] - out["usual"]
    out = out[(out["this_trip"] != 0) | (out["usual"] != 0)]
    order = out[["this_trip", "usual"]].max(axis=1).sort_values(ascending=False, kind="stable").index
    return out.loc[order].rename_axis("category").reset_index()


def daily_spending(rows: pd.DataFrame, trip: str) -> pd.DataFrame:
    """Cost per trip day (index: every day, spending or not) and category."""
    mine = rows[rows["trip"] == trip]
    days = pd.date_range(mine["trip_start"].iloc[0], mine["trip_end"].iloc[0])
    on_trip = mine[mine["paid_when"] == ON_TRIP]
    table = on_trip.assign(day=pd.to_datetime(on_trip["expense_date"])).pivot_table(
        index="day", columns="category", values="cost", aggfunc="sum", fill_value=0.0)
    return table.reindex(days, fill_value=0.0)


def by_trip_and_category(rows: pd.DataFrame, overview: pd.DataFrame, view: str) -> pd.DataFrame:
    """Trips (overview order) x categories: 'total' $, 'per_day' $ or 'share' %."""
    table = rows.pivot_table(index="trip", columns="category", values="cost",
                             aggfunc="sum", fill_value=0.0).reindex(overview["trip"])
    if view == "per_day":
        return table.div(overview.set_index("trip")["days"], axis=0)
    if view == "share":
        total = table.sum(axis=1)
        return table.div(total.where(total > 0), axis=0).fillna(0.0) * 100
    return table


def by_year(overview: pd.DataFrame) -> pd.DataFrame:
    """One row per trip year (from the trip name), latest first."""
    year = pd.to_datetime(overview["trip_month"]).dt.year.rename("year")
    out = overview.groupby(year).agg(
        trips=("trip", "count"), days=("days", "sum"), total=("total", "sum")).reset_index()
    out["per_trip"] = out["total"] / out["trips"]
    out["per_day"] = out["total"] / out["days"]
    return out.sort_values("year", ascending=False).reset_index(drop=True)


def headline(overview: pd.DataFrame, categories: pd.DataFrame, trip: str) -> str:
    """One sentence: this trip per day against the usual, and what drives it."""
    row = overview.set_index("trip").loc[trip]
    usual = usual_per_day(overview, trip)
    if not usual:
        return ""
    gap = row["per_day"] - usual
    pct = abs(gap) / usual * 100
    if pct < 5:
        return f"A usual trip for me: ${row['per_day']:,.2f} a day, against ${usual:,.2f} on my other trips."
    more = gap > 0
    text = (f"This trip cost {pct:.0f}% {'more' if more else 'less'} per day than my other trips "
            f"(${row['per_day']:,.2f} against ${usual:,.2f}).")
    drivers = categories.sort_values("difference", ascending=not more)
    top = drivers.iloc[0]
    if (top["difference"] > 0) == more and top["difference"] != 0:
        text += (f" The biggest reason is {top['category']}: ${abs(top['difference']):,.2f} "
                 f"{'more' if more else 'less'} a day.")
    return text
