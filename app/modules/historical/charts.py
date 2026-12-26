"""Plotly charts of the Historical Stats page.

No forced background: the charts are transparent and take Streamlit's
theme, so they read well in dark and light mode. Money and % show 2 decimals.
"""
from __future__ import annotations

import pandas as pd  # type: ignore
import plotly.graph_objects as go  # type: ignore

from modules.historical.view_data import NEW, NOT_SPLIT
from utils.card_colors import DETAIL, MAIN
from utils.money_rules import (
    HOUSING, HOUSING_FROM_FUNDS, NON_HOUSING, NON_HOUSING_FROM_FUNDS,
)
from utils.formatting import money  # noqa: F401  (pages import it from here)

FONT_SIZE = 15
CHART_HEIGHT = 460
# Spending: two shades of one warm colour, so it never looks like a fund.
HOUSING_COLOR = "#c8507a"
NON_HOUSING_COLOR = "#6fa3e6"  # blue, like the (non-housing) category heatmap
NOT_SPLIT_COLOR = "#5b6472"
EARNING_COLOR = "#a3c95b"      # lime green: money in, used for nothing else
SPENDING_GREY = "#8a94a6"      # money leaving
SAVING_LINE_COLOR = "#a78bfa"
LONG_TERM_COLOR = "#f5a524"
# Monthly saving bar on the saving-rate chart.
SAVING_BAR_COLOR = "#2ec4b6"
# Dark text inside the saving-rate label boxes (readable on both line colours).
LABEL_ON_LINE = "#1a1a1a"
UP_COLOR = "#ff6b6b"     # spending went up
DOWN_COLOR = "#3ecf8e"   # spending went down
NEW_COLOR = "#9aa7b8"
# Fund colours by role; other funds take the spare colours in order.
ROLE_COLORS = {
    "retirement": "#8b6ad8",   # purple, so it never looks like non-housing blue
    "medium_term": "#f07a3a",
    "travel": "#14b88f",
    "emergency": "#f0b000",
    "family": "#e0609f",
}
SPARE_COLORS = ["#58c4dd", "#d98c5f", "#7c8ba1", "#c9a227"]
# Category chart, one colour per year (latest last).
YEAR_COLORS = ["#9aa7b8", "#5fa8f5", "#2f7fe0", "#b07ce0", "#14b88f", "#f07a3a"]
LABEL_MIN_SHARE = 0.06
# Income by source / payer: each name keeps one colour in every year. The
# colour comes from the name's place in its Admin list (oldest first), so
# picking another year, or a year without some sources, never repaints them.
INCOME_COLORS = ["#5fa8f5", "#f07a3a", "#14b88f", "#b07ce0", "#f0b000", "#e0609f",
                 "#58c4dd", "#a3c95b", "#d98c5f", "#8b6ad8", "#2ec4b6", "#c9a227"]
INCOME_UNSET_COLOR = "#7c8ba1"  # "(not set)" / "(no source)"


# These categories keep one colour in the "By category" chart, whatever else
# was bought in the period.
GROCERY_COLOR = "#f5a524"
CAR_COLOR = "#58c4dd"
DONATION_COLOR = "#3ecf8e"
# KPI cards, in page order: orange first row, blue second row.
CARD_COLORS = {
    "total_cash": MAIN,
    "regular_spending": MAIN,
    "monthly_saving": MAIN,
    "retirement": MAIN,
    "housing": DETAIL,
    "grocery": DETAIL,
    "car": DETAIL,
    "giving": DETAIL,
}


def card_css() -> str:
    """One rule per KPI card (container key historical_card_<name>): a colour
    strip on top of a neutral card, like the House Expenses cards."""
    rules = [
        f".st-key-historical_card_{name} {{ border-top: 4px solid {color}; "
        "background: rgba(128, 128, 128, 0.08); }"
        for name, color in CARD_COLORS.items()
    ]
    return "<style>\n" + "\n".join(rules) + "\n</style>"


def pct(value: float | None) -> str:
    return "" if value is None else f"{value * 100:.2f}%"


def _layout(fig: go.Figure, height: int, **kw) -> go.Figure:
    fig.update_layout(
        height=height,
        margin=dict(l=10, r=10, t=40, b=10),
        font=dict(size=FONT_SIZE),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0, font=dict(size=FONT_SIZE),
                    traceorder="normal"),
        hoverlabel=dict(font_size=FONT_SIZE),
        **kw,
    )
    fig.update_xaxes(tickfont=dict(size=FONT_SIZE - 1))
    fig.update_yaxes(tickfont=dict(size=FONT_SIZE - 1))
    return fig


def fund_colors(funds: list[str], role_by_fund: dict[str, str]) -> dict[str, str]:
    colors, spare = {}, iter(SPARE_COLORS * 3)
    for fund in funds:
        role = role_by_fund.get(fund)
        colors[fund] = ROLE_COLORS.get(role) or next(spare)
    return colors


MAX_TOTAL_LABELS = 6


def _totals_on_top(fig, labels, heights, totals) -> None:
    """Bold total above each bar; with many bars (months) only on hover."""
    many = len(labels) > MAX_TOTAL_LABELS
    fig.add_scatter(
        x=labels, y=heights, mode="markers" if many else "text",
        marker=dict(size=14, opacity=0) if many else None,
        text=[f"<b>{money(v)}</b>" for v in totals], textposition="top center",
        textfont=dict(size=FONT_SIZE), showlegend=False,
        hovertemplate="%{x} · total %{text}<extra></extra>" if many else None,
        hoverinfo=None if many else "skip",
    )


def spending_chart(df: pd.DataFrame, unit: str) -> go.Figure:
    """Stacked bars: housing (bottom), non-housing, paid from funds (hatched),
    $ and % of the bar, total on top. With many bars (months) the bars show
    the % only; $ is on hover."""
    many = df["label"].nunique() > MAX_TOTAL_LABELS
    fig = go.Figure()
    parts = ((HOUSING, HOUSING_COLOR, "white"),
             (HOUSING_FROM_FUNDS, HOUSING_COLOR, "white"),
             (NON_HOUSING, NON_HOUSING_COLOR, "#1f2633"),
             (NON_HOUSING_FROM_FUNDS, NON_HOUSING_COLOR, "white"))
    for rank, (part, color, text_color) in enumerate(parts):
        d = df[df["part"] == part]
        if d.empty:
            continue
        hatched = part in (HOUSING_FROM_FUNDS, NON_HOUSING_FROM_FUNDS)
        fig.add_bar(
            x=d["label"], y=d["amount"], name=part, legendrank=rank + 1,
            marker=dict(color="rgba(0,0,0,0)" if hatched else color,
                        line=dict(color=color, width=1.5 if hatched else 0),
                        pattern=dict(shape="/", fgcolor=color, solidity=0.3)
                        if hatched else None),
            text=[pct(s) if many else f"{money(a)}<br>{pct(s)}"
                  for a, s in zip(d["amount"], d["share"])],
            textposition="inside", insidetextanchor="middle", textangle=0,
            textfont=dict(color=text_color, size=FONT_SIZE - 1),
            hovertemplate=f"%{{x}} · {part}<br>%{{y:$,.2f}}{unit}<extra></extra>",
        )
    totals = df.groupby("label", sort=False)["amount"].sum()
    _totals_on_top(fig, list(totals.index), list(totals.values), list(totals.values))
    fig.update_yaxes(tickprefix="$", tickformat=",.0f", rangemode="tozero")
    fig.update_xaxes(type="category")
    return _layout(fig, CHART_HEIGHT, barmode="stack", uniformtext_minsize=13,
                   uniformtext_mode="hide")


def change_label(change) -> str:
    """▲ +12.30% (red, spending up), ▼ -8.10% (green), or "new" (grey)."""
    if change is None or (isinstance(change, float) and pd.isna(change)):
        return ""
    if change == NEW:
        return f"<span style='color:{NEW_COLOR}'><b>new</b></span>"
    up = change > 0
    arrow, color = ("▲", UP_COLOR) if up else ("▼", DOWN_COLOR)
    return f"<span style='color:{color}'><b>{arrow} {change * 100:+.2f}%</b></span>"


def category_chart(df: pd.DataFrame, unit: str, compare_label: str | None,
                   as_amount: bool = False) -> go.Figure:
    """One year: horizontal bars, label = $ · % of non-housing · change.
    All years: a heatmap (category x year), cell = % of that year's
    non-housing spending, $ on hover. Both fit the height of the chart next
    to them."""
    order = list(dict.fromkeys(df["category"]))
    groups = list(dict.fromkeys(df["group"]))
    if len(groups) > 1:
        return _category_heatmap(df, order, groups, unit, as_amount)
    fig = go.Figure()
    text = []
    for a, s, c in zip(df["amount"], df["share"], df["change"]):
        bits = [f"{money(a)}{unit}", pct(s)]
        if compare_label:
            label = change_label(c)
            if label:
                bits.append(label)
        text.append(" · ".join(bits))
    fig.add_bar(
        y=df["category"], x=df["amount"], orientation="h",
        marker_color=NON_HOUSING_COLOR, text=text, textposition="outside",
        cliponaxis=False, textfont=dict(size=FONT_SIZE - 1),
        customdata=df["share"] * 100,
        hovertemplate=("%{y}<br>%{x:$,.2f}" + unit + " · %{customdata:.2f}% of non-housing "
                       "from earning<extra></extra>"),
    )
    fig.update_yaxes(categoryorder="array", categoryarray=order, autorange="reversed")
    fig.update_xaxes(tickprefix="$", tickformat=",.0f", rangemode="tozero")
    max_x = float(df["amount"].max()) if not df.empty else 0
    fig.update_xaxes(range=[0, max_x * 2.1 or 1])
    return _layout(fig, max(CHART_HEIGHT, 60 + 30 * len(order)), showlegend=False, bargap=0.3)


def _category_heatmap(df, order, groups, unit, as_amount: bool = False) -> go.Figure:
    """Cell = % of the year's non-housing spending from earning, or the $ amount."""
    z, text, hover = [], [], []
    for cat in order:
        zr, tr, hr = [], [], []
        for group in groups:
            row = df[(df["category"] == cat) & (df["group"] == group)]
            share_ = float(row["share"].iloc[0]) if not row.empty else 0.0
            amount = float(row["amount"].iloc[0]) if not row.empty else 0.0
            zr.append((amount if as_amount else share_ * 100) if amount else None)
            tr.append((money(amount) if as_amount else pct(share_)) if amount else "")
            hr.append(f"{cat} · {group}<br>{money(amount)}{unit} · {pct(share_)}")
        z.append(zr)
        text.append(tr)
        hover.append(hr)
    fig = go.Figure(go.Heatmap(
        z=z, x=groups, y=order, text=text, texttemplate="%{text}",
        textfont=dict(size=FONT_SIZE - 1), customdata=hover,
        hovertemplate="%{customdata}<extra></extra>", xgap=3, ygap=3,
        # One blue scale: light = small, dark = large (not red: nothing is wrong).
        colorscale=[[0, "#dbe9fb"], [0.5, "#6fa3e6"], [1, "#163f80"]],
        showscale=False,
    ))
    fig.update_yaxes(autorange="reversed", type="category")
    fig.update_xaxes(type="category", side="top")
    return _layout(fig, max(CHART_HEIGHT, 60 + 28 * len(order)))


def dollar_chart(df: pd.DataFrame, colors: dict[str, str], unit: str,
                 saved: pd.DataFrame | None = None) -> go.Figure:
    """100% bars: what share of Total cash went to each part. ``saved`` adds
    the total saved into funds at the end of each bar."""
    labels = list(dict.fromkeys(df["label"]))
    parts = list(dict.fromkeys(df["part"]))
    base = {HOUSING: HOUSING_COLOR, NON_HOUSING: NON_HOUSING_COLOR, NOT_SPLIT: NOT_SPLIT_COLOR}
    fig = go.Figure()
    for rank, part in enumerate(parts):
        d = df[df["part"] == part]
        text_color = "#1f2633" if part == NON_HOUSING else "white"
        fig.add_bar(
            y=d["label"], x=d["share"] * 100, name=part, orientation="h", legendrank=rank + 1,
            marker_color=base.get(part, colors.get(part, "#888")),
            text=[pct(s) if s >= LABEL_MIN_SHARE else "" for s in d["share"]],
            textposition="inside", insidetextanchor="middle", textangle=0,
            textfont=dict(color=text_color, size=FONT_SIZE - 1),
            customdata=d["amount"],
            hovertemplate=(f"%{{y}} · {part}<br>%{{x:.2f}}% of Total cash"
                           f" · %{{customdata:$,.2f}}{unit}<extra></extra>"),
        )
    top = max(100, float(df.groupby("label")["share"].sum().max() * 100) if not df.empty else 100)
    many = len(labels) > MAX_TOTAL_LABELS
    if saved is not None and not saved.empty:
        for lbl, a, s_ in zip(saved["label"], saved["amount"], saved["share"]):
            # y by position: a year label like "2024" would be read as category
            # number 2024 and squash the chart.
            fig.add_annotation(
                x=top, y=labels.index(lbl), xref="x", yref="y", xanchor="left", showarrow=False,
                xshift=8, align="left", font=dict(size=FONT_SIZE - 2),
                text=(f"Saved <b>{money(a)}</b>" if many
                      else f"<b>Saved</b><br>{money(a)}{unit}"),
                hovertext=f"{lbl} · saved into funds {money(a)}{unit} · {pct(s_)} of Total cash",
            )
    fig.update_yaxes(categoryorder="array", categoryarray=labels, autorange="reversed",
                     type="category")
    fig.update_xaxes(ticksuffix="%", range=[0, top], tickvals=[0, 25, 50, 75, 100])
    height = max(CHART_HEIGHT, 120 + (30 if many else 42) * len(labels))
    fig = _layout(fig, height, barmode="stack", bargap=0.25)
    fig.update_layout(margin=dict(l=10, r=(140 if many else 130) if saved is not None else 30,
                                  t=40, b=10))
    return fig


def saving_trend_chart(df: pd.DataFrame, unit: str, long_term_label: str) -> go.Figure:
    """Earning, regular spending and monthly saving bars ($); saving rate and long-term
    saving rate lines (% of earning, right axis)."""
    fig = go.Figure()
    fig.add_bar(x=df["label"], y=df["earning"], name="Monthly earning",
                marker_color=EARNING_COLOR,
                hovertemplate=f"%{{x}} · earning<br>%{{y:$,.2f}}{unit}<extra></extra>")
    fig.add_bar(x=df["label"], y=df["spending"], name="Regular spending",
                marker_color=SPENDING_GREY,
                hovertemplate=f"%{{x}} · regular spending<br>%{{y:$,.2f}}{unit}<extra></extra>")
    if "saving" in df:
        fig.add_bar(x=df["label"], y=df["saving"], name="Monthly saving",
                    marker_color=SAVING_BAR_COLOR,
                    hovertemplate=(f"%{{x}} · saved into funds<br>%{{y:$,.2f}}{unit}"
                                   "<extra></extra>"))
    few = len(df) <= MAX_TOTAL_LABELS
    lines = (("saving_rate", "Saving rate (all funds)", SAVING_LINE_COLOR, "solid", 18),
             ("long_term_rate", long_term_label, LONG_TERM_COLOR, "dash", -18))
    values = []
    for col, name, color, dash, shift in lines:
        y = df[col].astype(float) * 100
        values.append(y)
        fig.add_scatter(
            x=df["label"], y=y, name=name, yaxis="y2", mode="lines+markers",
            line=dict(color=color, width=3, dash=dash), marker=dict(size=8),
            hovertemplate=f"%{{x}} · {name}<br>%{{y:.2f}}% of earning<extra></extra>",
        )
        if not few:
            continue
        # Labels as small filled boxes in the line's colour with dark text, so
        # they stay readable on top of a bar. All-funds above the point,
        # long-term below it. x is the bar's position: plotly reads "2024" as a
        # number, not as the category.
        for i, v in enumerate(y):
            if pd.isna(v):
                continue
            fig.add_annotation(
                x=i, y=v, xref="x", yref="y2", text=f"<b>{v:.1f}%</b>", showarrow=False,
                yshift=shift, bgcolor=color, borderpad=3,
                font=dict(color=LABEL_ON_LINE, size=FONT_SIZE - 1),
            )
    both = pd.concat(values)
    top = max(100.0, float(both.max(skipna=True) or 0) + 10)
    bottom = min(0.0, float(both.min(skipna=True) or 0) - 10)
    fig = _layout(fig, CHART_HEIGHT, barmode="group", bargap=0.3)
    fig.update_layout(
        yaxis=dict(tickprefix="$", tickformat=",.0f", rangemode="tozero"),
        yaxis2=dict(overlaying="y", side="right", ticksuffix="%", range=[bottom, top],
                    dtick=20,
                    showgrid=False, tickfont=dict(size=FONT_SIZE - 1)),
    )
    fig.update_xaxes(type="category")
    return fig


def income_colors(names: list[str]) -> dict[str, str]:
    """One fixed colour per income source or payer. `names` = the full list
    in a stable order (Admin list by id, so renames keep their colour);
    names starting with "(" (not set / no source) are grey."""
    colors, i = {}, 0
    for name in dict.fromkeys(names):
        if name.startswith("("):
            colors[name] = INCOME_UNSET_COLOR
        else:
            colors[name] = INCOME_COLORS[i % len(INCOME_COLORS)]
            i += 1
    return colors


def income_chart(df: pd.DataFrame, order: list[str] | None = None,
                 by: str = "source", names: list[str] | None = None) -> go.Figure:
    """Stacked monthly earning by source (or by payer). `order` = the bar
    labels left to right (Jan to Dec, or oldest year first); without it
    plotly orders the bars by the first source that has them, so a month
    could jump out of place. `names` = every source (or payer) in a stable
    order: it fixes each one's colour and stack position for all years."""
    fig = go.Figure()
    df = df.groupby(["label", by], as_index=False, sort=False)["amount"].sum()
    present = list(dict.fromkeys(df[by]))
    full = [*(names or []), *sorted(present)]
    colors = income_colors(full)
    rank = {name: i for i, name in enumerate(dict.fromkeys(full))}
    for source in sorted(present, key=rank.__getitem__):
        d = df[df[by] == source]
        fig.add_bar(x=d["label"], y=d["amount"], name=source, marker_color=colors[source],
                    hovertemplate=f"%{{x}} · {source}<br>%{{y:$,.2f}}<extra></extra>")
    fig.update_yaxes(tickprefix="$", tickformat=",.0f")
    if order:
        shown = set(df["label"])
        fig.update_xaxes(type="category", categoryorder="array",
                         categoryarray=[label for label in order if label in shown])
    else:
        fig.update_xaxes(type="category")
    return _layout(fig, 380, barmode="stack")


CATEGORY_PALETTE = ["#6fa3e6", "#f5a524", "#3ecf8e", "#b07ce0", "#f07a3a", "#58c4dd",
                    "#e0609f", "#c9a227", "#14b88f", "#9aa7b8", "#d98c5f", "#5fa8f5"]


def category_month_colors(cats: list[str], fixed: dict[str, str]) -> dict[str, str]:
    """Housing and the ``fixed`` categories keep their own
    colour in every period; the rest take the other palette colours in order."""
    fixed = {"Housing": HOUSING_COLOR, **fixed}
    spare = [c for c in CATEGORY_PALETTE if c not in fixed.values()]
    others = [c for c in cats if c not in fixed]
    return {**{c: fixed[c] for c in cats if c in fixed},
            **{c: spare[i % len(spare)] for i, c in enumerate(others)}}


def category_month_chart(df: pd.DataFrame, unit: str, order: list[str] | None = None,
                         fixed: dict[str, str] | None = None) -> go.Figure:
    """Stacked bars (Stage 6b): each bar's regular spending by category,
    Housing at the bottom in the housing colour; hover shows $ and % of that
    bar's regular spending."""
    fig = go.Figure()
    cats = list(dict.fromkeys(df["category"]))
    colors = category_month_colors(cats, fixed or {})
    for cat in cats:
        d = df[df["category"] == cat]
        fig.add_bar(
            x=d["label"], y=d["amount"], name=cat, marker_color=colors[cat],
            customdata=[pct(s) for s in d["share"]],
            hovertemplate=f"%{{x}} · {cat}<br>%{{y:$,.2f}}{unit} · %{{customdata}} of "
                          "regular spending<extra></extra>",
        )
    totals = df.groupby("label", sort=False)["amount"].sum()
    _totals_on_top(fig, list(totals.index), list(totals.values), list(totals.values))
    fig.update_yaxes(tickprefix="$", tickformat=",.0f", rangemode="tozero")
    # Bars in calendar order (Jan to Dec, or year by year), not in the order
    # each category's first bar happens to appear.
    order = order or list(dict.fromkeys(df["label"]))
    fig.update_xaxes(type="category", categoryorder="array", categoryarray=order)
    return _layout(fig, CHART_HEIGHT, barmode="stack")
