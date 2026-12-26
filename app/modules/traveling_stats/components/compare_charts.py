"""Charts of the Compare trips tab. No fixed background or text color:
Streamlit's light or dark theme sets them."""
from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go  # type: ignore

from modules.traveling_stats.components.trip_category_chart import ME_COLOR

# Order checked for color blindness between neighbours in a stack.
CATEGORY_COLORS = ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef"]
GREY = "#8a94a3"  # Others, and "my other trips"
GRID = "rgba(138,148,163,0.25)"


def category_colors(order: list[str]) -> dict[str, str]:
    """One color per category for every chart of the tab; Others is grey."""
    named = [c for c in order if c != "Others"]
    return {**dict(zip(named, CATEGORY_COLORS)), "Others": GREY}


def _layout(fig: go.Figure, height: int, **extra) -> go.Figure:
    fig.update_layout(
        height=height, margin=dict(l=10, r=10, t=50, b=10), font=dict(size=15), bargap=0.35,
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0, traceorder="normal",
                    font=dict(size=15), title=None),
        **extra,
    )
    fig.update_xaxes(tickfont=dict(size=15), tickformat=",")
    fig.update_yaxes(tickfont=dict(size=15), tickformat=",")
    return fig


def per_day_chart(table: pd.DataFrame) -> go.Figure:
    """Per category: this trip next to my other trips, $ per day."""
    data = table.iloc[::-1]  # biggest at the top
    fig = go.Figure()
    # Horizontal groups draw the last trace on top, so "this trip" goes last.
    for col, name, color in (("usual", "My other trips", GREY), ("this_trip", "This trip", ME_COLOR)):
        fig.add_bar(
            y=data["category"], x=data[col], name=name, orientation="h", marker_color=color,
            text=[f"${v:,.0f}" for v in data[col]], textposition="outside", cliponaxis=False,
            hovertemplate="%{y}<br>" + name + ": $%{x:,.2f} a day<extra></extra>",
        )
    top = float(data[["usual", "this_trip"]].max().max() or 1)
    fig = _layout(fig, max(280, 62 * len(data) + 90), barmode="group")
    fig.update_layout(legend_traceorder="reversed", bargroupgap=0.08)
    fig.update_xaxes(tickprefix="$", gridcolor=GRID, range=[0, top * 1.18])
    return fig


def daily_chart(table: pd.DataFrame, colors: dict[str, str]) -> go.Figure:
    """Each day of the trip, stacked by category."""
    days = [f"{d:%b} {d.day}" for d in table.index]
    fig = go.Figure()
    for category in [c for c in colors if c in table.columns]:
        fig.add_bar(
            x=days, y=table[category], name=category, marker_color=colors[category],
            hovertemplate="%{x}<br>" + category + ": $%{y:,.2f}<extra></extra>",
        )
    fig = _layout(fig, 380, barmode="stack", showlegend=True)
    fig.update_xaxes(type="category", categoryorder="array", categoryarray=days)
    fig.update_yaxes(tickprefix="$", gridcolor=GRID, rangemode="tozero")
    return fig


def trips_chart(table: pd.DataFrame, colors: dict[str, str], view: str, selected: str) -> go.Figure:
    """Every trip as one bar, stacked by category; the picked trip is bold."""
    data = table.iloc[::-1]  # latest trip at the top
    labels = [f"<b>▶ {t}</b>" if t == selected else t for t in data.index]
    share = view == "share"
    value = "%{x:.1f}%" if share else "$%{x:,.2f}" + (" a day" if view == "per_day" else "")
    fig = go.Figure()
    for category in [c for c in colors if c in data.columns]:
        fig.add_bar(
            y=labels, x=data[category], name=category, orientation="h",
            marker_color=colors[category],
            hovertemplate="%{y}<br>" + category + ": " + value + "<extra></extra>",
        )
    totals = data.sum(axis=1)
    top = float(totals.max() or 1)
    if not share:
        fig.add_scatter(
            y=labels, x=totals, mode="text", showlegend=False, hoverinfo="skip", cliponaxis=False,
            text=[f"  ${v:,.0f}" for v in totals], textposition="middle right",
        )
    fig = _layout(fig, max(260, 42 * len(data) + 110), barmode="stack")
    fig.update_xaxes(gridcolor=GRID, range=[0, 101 if share else top * 1.12],
                     **({"ticksuffix": "%"} if share else {"tickprefix": "$"}))
    fig.update_yaxes(type="category")
    return fig
