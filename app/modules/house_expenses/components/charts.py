"""House spending per year: one small panel per type or category, one bar per year.

A new year adds one bar to each panel, so the section stays readable for many
years. Every bar carries its amount and share, so nothing hides behind a hover.
"""
from __future__ import annotations

from html import escape

import pandas as pd  # type: ignore
import streamlit as st  # type: ignore
from modules.house_expenses.components.palette import color_of
from utils.formatting import money

EXTRA_MORTGAGE = "Extra Mortgage"
TOTAL = "Total Spending"
TYPE_ORDER = [TOTAL, "Mortgage", "Regular Expenses", "Tax", "Repairs", "Other", EXTRA_MORTGAGE]
MAIN_CATEGORIES = [
    "Mortgage", "Tax", "Electricity", "Insurance", "Internet", "Oil", "Repair",
    "Snow Removal", "Water & Sewage",
]
OTHERS = "Others"
BY_TYPE, BY_CATEGORY = "By type", "By category"
TYPE_LABELS = {"Regular Expenses": "Regular maintenance", "Other": "Move-in, furniture + other"}

PANEL_CSS = """<style>
.year-grid {display: grid; gap: 14px; margin-bottom: 14px; grid-template-columns: repeat(auto-fill, minmax(340px, 1fr));}
.year-panel {padding: 14px 16px; border-radius: 10px; border: 1px solid rgba(128,128,128,.28);
  background: rgba(128,128,128,.06);}
.year-panel .name {display: flex; align-items: center; gap: 8px; font-size: 1.1rem; font-weight: 600; margin-bottom: 8px;}
.year-panel .dot {width: 12px; height: 12px; border-radius: 3px; background: var(--c);}
.year-panel .row {display: grid; grid-template-columns: 2.7rem 1fr 6.6rem 3.9rem; align-items: center; gap: 8px;
  padding: 3px 0; font-size: 1rem; font-variant-numeric: tabular-nums;}
.year-panel .bar {height: 14px; border-radius: 0 4px 4px 0; background: var(--c); opacity: .5;}
.year-panel .row.newest .bar {opacity: 1;}
.year-panel .row.newest {font-weight: 700;}
.year-panel .num {text-align: right;}
.year-panel .share {text-align: right; font-weight: 400; opacity: .85;}
</style>"""


def year_totals(rows: pd.DataFrame) -> pd.Series:
    """Spending per year without Extra Mortgage: the 100% of both views."""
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


def year_bars(row: pd.Series, totals: pd.Series, show_share: bool = True) -> list[dict]:
    """One bar per year, newest first. Width is the % of this row's biggest year;
    share is the % of all spending of that year (None = not shown)."""
    values = row.astype(float).fillna(0.0)
    biggest = values.max()
    bars = []
    for year in sorted(values.index, reverse=True):
        value, total = values[year], float(totals.get(year, 0))
        bars.append({
            "year": int(year),
            "value": value,
            "width": max(value / biggest * 100, 0.0) if biggest > 0 else 0.0,
            "share": value / total * 100 if show_share and total else None,
        })
    return bars


def _panel(label: str, bars: list[dict]) -> str:
    body = "".join(
        f"<div class='row{' newest' if i == 0 else ''}'><span>{bar['year']}</span>"
        f"<div><div class='bar' style='width:{bar['width']:.1f}%'></div></div>"
        f"<span class='num'>{money(bar['value']) if bar['value'] else '–'}</span>"
        f"<span class='share'>{'' if bar['share'] is None or not bar['value'] else format(bar['share'], '.2f') + '%'}</span></div>"
        for i, bar in enumerate(bars)
    )
    return (
        f"<div class='year-panel' style='--c:{color_of(label)}'>"
        f"<div class='name'><span class='dot'></span>{escape(TYPE_LABELS.get(label, label))}</div>{body}</div>"
    )


def yearly_panels(table: pd.DataFrame, totals: pd.Series) -> str:
    """The HTML of all panels. The total and Extra Mortgage are not part of the
    100%, so they show no share."""
    panels = [
        _panel(label, year_bars(row, totals, show_share=label not in (TOTAL, EXTRA_MORTGAGE)))
        for label, row in table.iterrows()
    ]
    return f"<div class='year-grid'>{''.join(panels)}</div>"


def spending_by_year(rows: pd.DataFrame) -> None:
    rows = rows.assign(year=rows["year"].astype(int))
    st.subheader("Spending by year")
    view = st.segmented_control(
        "Show spending", [BY_TYPE, BY_CATEGORY], default=BY_TYPE, key="house_year_view",
        label_visibility="collapsed") or BY_TYPE
    st.markdown(
        "The newest year is in full color. Bars compare the years **inside one box**; each box has its "
        "own scale. % = share of that year's spending, Extra Mortgage left out."
    )
    table = spending_by_type(rows) if view == BY_TYPE else spending_by_category(rows)
    st.markdown(PANEL_CSS + yearly_panels(table, year_totals(rows)), unsafe_allow_html=True)
