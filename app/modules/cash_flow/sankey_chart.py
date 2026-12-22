"""Draw cash-flow links as a plotly Sankey diagram."""
from __future__ import annotations

import plotly.graph_objects as go  # type: ignore

from modules.cash_flow.flows import (
    DEPOSIT_GROUPS, FROM_EARLIER, INCOME, INVESTMENT, KEPT, SAVING, SPENDING,
    WITHDRAWAL, Link,
)

# Colour carries the meaning of each flow; every node is also labelled.
KIND_COLORS = {
    INCOME: "#257de0",      # other money straight to a fund
    INVESTMENT: "#d6409f",  # investment returns straight to a fund
    SAVING: "#00b894",      # saved / moved between funds
    SPENDING: "#f47230",    # regular spending
    WITHDRAWAL: "#ec4647",  # spent from a fund
    KEPT: "#008a17",        # still saved in the fund
}

# Nodes stay neutral so the links carry the colour.
NODE_COLOR = "#5f6b7a"
CLEAR = "rgba(0,0,0,0)"
NODE_PAD = 14
MIN_HEIGHT = 560
ROW_HEIGHT = 34  # pixels per node in the fullest column
GHOST = "​"  # marks the invisible helper nodes
# Where the money-in bars stand (0..1 of the width): near the left edge,
# with their names in the space before them.
LEFT_BAR_X = 0.12

# Top-to-bottom order of the money-in bars on the left.
_LEFT_ORDER = {g: i for i, g in enumerate(DEPOSIT_GROUPS)}


def _rgba(hex_color: str, alpha: float) -> str:
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return f"rgba({r},{g},{b},{alpha})"


def _with_helpers(links: list[Link]) -> list[tuple[str, str, float, str | None, str]]:
    """The links to draw, plus invisible helper links that set the columns.

    Plotly lays every node out itself (so nothing is cut off and the chart
    fills its height); helpers only decide which column a node lands in:
    - each money-in bar gets an invisible bar on its left whose label is the
      bar's name, so the names sit outside the flows;
    - "taken from earlier savings" gets two, so it sits in the middle column.
    Returns (source, target, value, colour or None for clear, label of source).
    """
    has_inflow = {l.target for l in links}
    sources = []
    for l in links:
        if l.source not in has_inflow and l.source not in sources:
            sources.append(l.source)
    sources.sort(key=lambda n: _LEFT_ORDER.get(n, 9))
    size: dict[str, float] = {}
    for l in links:
        size[l.source] = size.get(l.source, 0.0) + float(l.value)

    drawn: list[tuple[str, str, float, str | None]] = []
    for n in sources:
        if n == FROM_EARLIER:
            drawn.append((GHOST + "e1", GHOST + "e2", size[n], None))
            drawn.append((GHOST + "e2", n, size[n], None))
        else:
            drawn.append((GHOST + n, n, size[n], None))
    for l in links:
        drawn.append((l.source, l.target, float(l.value), _rgba(KIND_COLORS[l.kind], 0.35)))
    return drawn


def _pin_left(fig, names, drawn, left_bars, plot_height):
    """Move the money-in bars (and their invisible name bars) near the left
    edge, so their names take less width. Every other node stays where
    plotly puts it; the bars keep plotly's scale, stacked from the top."""
    size_in: dict[str, float] = {}
    size_out: dict[str, float] = {}
    for s, t, v, _ in drawn:
        size_out[s] = size_out.get(s, 0.0) + v
        size_in[t] = size_in.get(t, 0.0) + v
    size = {n: max(size_in.get(n, 0.0), size_out.get(n, 0.0)) for n in names}
    depth = {n: 0 for n in names}
    for _ in names:
        for s, t, _, _ in drawn:
            depth[t] = max(depth[t], depth[s] + 1)
    last = max(depth.values(), default=0)
    columns: dict[int, list[str]] = {}
    for n in names:
        columns.setdefault(depth[n] if n in size_out else last, []).append(n)
    per_dollar = min(
        (plot_height - (len(ns) - 1) * NODE_PAD) / (sum(size[m] for m in ns) or 1.0)
        for ns in columns.values()
    )
    xs: list[float | None] = [None] * len(names)
    ys: list[float | None] = [None] * len(names)
    top = 0.0
    for ghost in sorted(left_bars, key=lambda g: _LEFT_ORDER.get(g[len(GHOST):], 9)):
        bar = ghost[len(GHOST):]
        h = size[bar] * per_dollar
        y = min(max((top + h / 2) / plot_height, 0.001), 0.999)
        for n, x in ((ghost, 0.001), (bar, LEFT_BAR_X)):
            xs[names.index(n)], ys[names.index(n)] = x, y
        top += h + NODE_PAD
    if any(x is not None for x in xs):
        fig.update_traces(node_x=xs, node_y=ys)


def _fullest_column(edges: list[tuple[str, str]]) -> int:
    names = {n for e in edges for n in e}
    depth = {n: 0 for n in names}
    for _ in names:  # longest path; the graph has no loops
        for s, t in edges:
            depth[t] = max(depth[t], depth[s] + 1)
    last = max(depth.values(), default=0)
    has_out = {s for s, _ in edges}
    count: dict[int, int] = {}
    for n in names:
        d = depth[n] if n in has_out else last
        count[d] = count.get(d, 0) + 1
    return max(count.values(), default=1)


def sankey_figure(links: list[Link], height: int = 640, fixed_layout: bool = True) -> go.Figure:
    """fixed_layout adds the helpers above (names of the money-in bars
    outside the flows); transfers draw the links as they are."""
    if fixed_layout:
        drawn = _with_helpers(links)
    else:
        drawn = [(l.source, l.target, float(l.value), _rgba(KIND_COLORS[l.kind], 0.35))
                 for l in links]

    names: list[str] = []
    for s, t, _, _ in drawn:
        for name in (s, t):
            if name not in names:
                names.append(name)
    index = {name: i for i, name in enumerate(names)}
    # Invisible bars that stand left of a money-in bar.
    left_bars = {GHOST + n for n in names
                 if not n.startswith(GHOST) and GHOST + n in index}

    def label(n: str) -> str:
        if n in left_bars:  # invisible bar: carries the money-in bar's name
            return n[len(GHOST):]
        if n.startswith(GHOST) or GHOST + n in left_bars:
            return ""
        return n

    real = [not n.startswith(GHOST) for n in names]
    fig = go.Figure(
        go.Sankey(
            arrangement="snap",
            valueformat=",.2f",
            node=dict(
                label=[label(n) for n in names],
                customdata=[n.lstrip(GHOST) for n in names],
                pad=NODE_PAD,
                thickness=16,
                line=dict(width=0),
                color=[NODE_COLOR if r else CLEAR for r in real],
                hovertemplate="<b>%{customdata}</b><br>$%{value:,.2f}<extra></extra>",
            ),
            link=dict(
                source=[index[s] for s, _, _, _ in drawn],
                target=[index[t] for _, t, _, _ in drawn],
                value=[v for _, _, v, _ in drawn],
                color=[c or CLEAR for _, _, _, c in drawn],
                customdata=[
                    t.lstrip(GHOST) if c is None else f"{s} → {t}"
                    for s, t, _, c in drawn
                ],
                # One template for every link (plotly takes no list here).
                hovertemplate="%{customdata}<br><b>$%{value:,.2f}</b><extra></extra>",
            ),
        )
    )
    rows = _fullest_column([(s, t) for s, t, _, _ in drawn])
    fig_height = max(height if fixed_layout else MIN_HEIGHT, MIN_HEIGHT, rows * ROW_HEIGHT)
    if fixed_layout:
        _pin_left(fig, names, drawn, left_bars, fig_height - 20)
    fig.update_layout(
        height=fig_height,
        margin=dict(l=10, r=10, t=10, b=10),
        font=dict(size=13),
    )
    return fig
