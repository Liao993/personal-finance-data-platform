"""House spending per year, by type and by category (horizontal bars)."""
from __future__ import annotations

import pandas as pd  # type: ignore
import plotly.graph_objects as go  # type: ignore
from utils.formatting import money

EXTRA_MORTGAGE = "Extra Mortgage"
TOTAL = "Total Spending"
TYPE_ORDER = [TOTAL, EXTRA_MORTGAGE, "Mortgage", "Regular Expenses", "Repairs", "Tax", "Other"]
MAIN_CATEGORIES = [
    "Mortgage", "Tax", "Electricity", "Insurance", "Internet", "Oil", "Repair",
    "Snow Removal", "Water & Sewage",
]
OTHERS = "Others"
# One hue, a step per year; every step is readable on dark and light.
YEAR_BLUES = ["#84b9f3", "#519ced", "#257de0", "#1b64be", "#1757ac"]


def year_totals(rows: pd.DataFrame) -> pd.Series:
    """Spending per year without Extra Mortgage: the 100% of both charts."""
    return rows[rows["house_category"] != EXTRA_MORTGAGE].groupby("year")["amount"].sum()


def spending_by_type(rows: pd.DataFrame) -> pd.DataFrame:
    """label x year, with the yearly total on top."""
    table = rows.pivot_table(index="house_summary_category", columns="year", values="amount", aggfunc="sum")
    table.loc[TOTAL] = year_totals(rows)
    return table.reindex([label for label in TYPE_ORDER if label in table.index])


def spending_by_category(rows: pd.DataFrame) -> pd.DataFrame:
    """label x year for the main categories; the rest is Others."""
    data = rows[rows["house_category"] != EXTRA_MORTGAGE]
    labels = data["house_category"].where(data["house_category"].isin(MAIN_CATEGORIES), OTHERS)
    table = data.assign(label=labels).pivot_table(index="label", columns="year", values="amount", aggfunc="sum")
    return table.reindex([label for label in [*MAIN_CATEGORIES, OTHERS] if label in table.index])


def year_colors(years: list[int]) -> dict[int, str]:
    """The newest year is the lightest blue, older years get darker."""
    newest_first = sorted(years, reverse=True)
    return {year: YEAR_BLUES[min(i, len(YEAR_BLUES) - 1)] for i, year in enumerate(newest_first)}


def yearly_bars(table: pd.DataFrame, totals: pd.Series) -> go.Figure:
    table = table.astype(float)
    years = sorted(table.columns)
    colors = year_colors(years)
    fig = go.Figure()
    for year in years:
        values = table[year]
        total = float(totals.get(year, 0))
        labels = [
            "" if pd.isna(v) or v == 0
            else f" {money(v)}" + (f" ({v / total * 100:.2f}%)" if total else "")
            for v in values
        ]
        fig.add_bar(
            y=table.index, x=values, name=str(year), orientation="h", marker_color=colors[year],
            text=labels, textposition="outside", cliponaxis=False, textfont=dict(size=13),
            hovertemplate="%{y}, " + str(year) + ": $%{x:,.2f}<extra></extra>",
        )
    biggest = float(table.max().max()) if not table.empty else 0.0
    fig.update_layout(
        barmode="group", bargap=0.25, bargroupgap=0.08,
        height=100 + len(table) * (20 * len(years) + 16),
        margin=dict(l=10, r=10, t=40, b=10), font=dict(size=14),
        legend=dict(orientation="h", yanchor="bottom", y=1.0, x=0, title=None, traceorder="normal"),
        xaxis=dict(visible=False, range=[min(0.0, float(table.min().min())), biggest * 1.45 or 1]),
        yaxis=dict(autorange="reversed", title=None),
    )
    return fig
