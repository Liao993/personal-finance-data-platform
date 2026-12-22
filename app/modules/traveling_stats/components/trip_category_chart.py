"""Stacked bars per traveling category: me and others in $, label = category
total and its % of the trip total (plan mockup travel_v2)."""
from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go  # type: ignore
from utils.formatting import money

ME_COLOR = "#2780e3"
OTHERS_COLOR = "#f47c30"


def _money(value: float) -> str:
    return money(value) if value else ""


def category_chart(breakdown: pd.DataFrame, me_label: str, others_label: str) -> go.Figure:
    data = breakdown.iloc[::-1]  # biggest category at the top
    cats = data["traveling_category"].tolist()
    fig = go.Figure()
    fig.add_bar(
        y=cats, x=data["me"], name=me_label, orientation="h", marker_color=ME_COLOR,
        text=[_money(v) for v in data["me"]], textposition="inside", insidetextanchor="end", textangle=0,
        insidetextfont=dict(color="white", size=17),
        hovertemplate="%{y}<br>" + me_label + ": $%{x:,.2f}<extra></extra>",
    )
    fig.add_bar(
        y=cats, x=data["others"], name=others_label, orientation="h", marker_color=OTHERS_COLOR,
        text=[_money(v) for v in data["others"]], textposition="inside", insidetextanchor="end", textangle=0,
        insidetextfont=dict(color="white", size=17),
        hovertemplate="%{y}<br>" + others_label + ": $%{x:,.2f}<extra></extra>",
    )
    # Category total and % of trip, just past the end of each bar.
    fig.add_scatter(
        y=cats, x=data["total"], mode="text", showlegend=False, hoverinfo="skip",
        text=[f"  <b>${t:,.2f}</b>  ({p:.2f}% of trip)" for t, p in zip(data["total"], data["pct_of_trip"])],
        textposition="middle right", textfont=dict(size=18),
    )
    max_total = float(data["total"].max()) if not data.empty else 0.0
    fig.update_layout(
        barmode="stack",
        height=max(300, 80 * len(cats) + 110),
        margin=dict(l=10, r=10, t=60, b=10),
        # No fixed background: Streamlit's light or dark theme sets the colors,
        # so the total labels stay readable in both.
        font=dict(size=16),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0, traceorder="normal",
                    font=dict(size=18), title=None),
        xaxis=dict(tickprefix="$", range=[0, max_total * 1.4 or 1], tickfont=dict(size=15)),
        yaxis=dict(tickfont=dict(size=17)),
        uniformtext=dict(minsize=15, mode="hide"),
        clickmode="event+select",
    )
    return fig
