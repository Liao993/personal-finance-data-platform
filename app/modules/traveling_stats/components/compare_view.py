"""The Compare trips tab: the picked trip against my other trips, day by day,
then every trip and every year."""
from __future__ import annotations

import pandas as pd
import streamlit as st  # type: ignore

from backend.trip_backend import fetch_trip_insights
from modules.traveling_stats.components.compare_charts import (
    category_colors, daily_chart, per_day_chart, trips_chart,
)
from modules.traveling_stats.middle_layer import trip_compare as tc
from utils.formatting import money

MINE, WHOLE = "What I paid", "Whole trip"
VIEWS = {"Total cost": "total", "Cost per day": "per_day", "Share by category": "share"}


def _md(text: str) -> str:
    """Dollar signs as text: two of them would start a formula."""
    return text.replace("$", r"\$")


def _card(column, label: str, value: str, note: str) -> None:
    with column.container(border=True):
        st.markdown(f"#### {label}")
        st.markdown(f"## {_md(value)}")
        st.markdown(_md(note))


def _day(value) -> str:
    return f"{value:%b} {value.day}"


def _against(value: float, usual: float | None) -> str:
    if not usual:
        return "No other trip to compare with"
    return f"{abs(value - usual) / usual * 100:.0f}% {'above' if value >= usual else 'below'} my other trips ({money(usual)})"


def _cards(rows: pd.DataFrame, overview: pd.DataFrame, trip: str) -> None:
    row = overview.set_index("trip").loc[trip]
    others = overview[overview["trip"] != trip]["total"]
    rank = int((overview["total"] > row["total"]).sum()) + 1
    mine = rows[rows["trip"] == trip]
    biggest = mine.loc[mine["cost"].idxmax()]
    days = int(row["days"])
    c1, c2, c3, c4 = st.columns(4)
    _card(c1, "Trip cost", money(row["total"]),
          f"**No. {rank} of {len(overview)}** trips by cost  \n"
          + _against(row["total"], float(others.mean()) if len(others) else None))
    _card(c2, "Per day", money(row["per_day"]),
          f"**{days} day{'s' if days != 1 else ''}**, {_day(row['trip_start'])} to {_day(row['trip_end'])}  \n"
          + _against(row["per_day"], tc.usual_per_day(overview, trip)))
    _card(c3, "Booked ahead", f"{row['booked_ahead_pct']:.0f}%",
          f"**{money(row['booked_ahead'])}** paid before the trip  \nThe rest was paid on the trip or after it")
    share = biggest["cost"] / row["total"] * 100 if row["total"] else 0
    _card(c4, "Biggest expense", money(biggest["cost"]),
          f"**{biggest['items']}**  \n{biggest['category']}  \n{share:.0f}% of the trip")


def _all_trips(rows, overview, colors, trip) -> None:
    st.header("All trips", divider="gray")
    view = VIEWS[st.segmented_control(
        "Show", list(VIEWS), default="Total cost", key="travel_compare_view",
        label_visibility="collapsed") or "Total cost"]
    st.markdown("Latest trip at the top. ▶ marks the trip picked above. Hover for the amounts.")
    st.plotly_chart(
        trips_chart(tc.by_trip_and_category(rows, overview, view), colors, view, trip),
        use_container_width=True, key="travel_compare_trips")

    dollars = st.column_config.NumberColumn
    st.subheader("Year by year")
    st.dataframe(
        tc.by_year(overview), hide_index=True, use_container_width=True,
        column_config={
            "year": dollars("Year", format="%d"), "trips": "Trips", "days": "Days away",
            "total": dollars("Total", format="dollar"),
            "per_trip": dollars("Average trip", format="dollar"),
            "per_day": dollars("Per day", format="dollar"),
        })
    with st.expander("All trips as a table"):
        st.dataframe(
            overview.drop(columns=["trip_month"]), hide_index=True, use_container_width=True,
            column_config={
                "trip": "Trip", "trip_start": st.column_config.DateColumn("First day"),
                "trip_end": st.column_config.DateColumn("Last day"), "days": "Days",
                "total": dollars("Total", format="dollar"),
                "booked_ahead": dollars("Booked ahead", format="dollar"),
                "booked_ahead_pct": dollars("Booked ahead %", format="%.0f%%"),
                "per_day": dollars("Per day", format="dollar"), "top_category": "Biggest category",
            })


def compare_view(trip: str) -> None:
    raw = fetch_trip_insights()
    if raw.empty or trip not in set(raw["trip"]):
        st.info("Nothing to compare yet.")
        return
    count = st.segmented_control("Count", [MINE, WHOLE], default=MINE, key="travel_compare_count") or MINE
    rows = tc.with_cost(raw, only_mine=count == MINE)
    overview = tc.trip_overview(rows)
    colors = category_colors(tc.category_order(rows))
    categories = tc.per_day_by_category(rows, trip)

    st.header(f"{trip} against my other trips", divider="gray")
    text = tc.headline(overview, categories, trip)
    if text:
        st.markdown(f"##### {_md(text)}")
    _cards(rows, overview, trip)
    st.markdown("Trip days are estimated from the expense dates: bookings paid more than a week "
                "earlier are not counted as trip days. Cost per day includes flights and hotels.")

    left, right = st.columns(2)
    with left:
        st.subheader("Cost per day by category")
        if categories.empty:
            st.info("I paid nothing on this trip. Pick Whole trip to see it.")
        else:
            st.plotly_chart(per_day_chart(categories), use_container_width=True, key="travel_compare_per_day")
    with right:
        st.subheader("Day by day")
        daily = tc.daily_spending(rows, trip)
        on_trip = float(daily.to_numpy().sum())
        off_trip = float(overview.set_index("trip").loc[trip, "total"]) - on_trip
        if on_trip:
            st.plotly_chart(daily_chart(daily, colors), use_container_width=True, key="travel_compare_daily")
        else:
            st.info("Nothing was paid during the trip itself.")
        if round(off_trip, 2):
            st.markdown(_md(f"Not drawn: {money(off_trip)} paid before or after the trip."))
    _all_trips(rows, overview, colors, trip)
