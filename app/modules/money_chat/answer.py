"""Run a Request on the dbt metrics and put the result into words.

Every number comes from the database through MetricFlow's SQL. The sentence is
filled in here, never written by the model, so it can't state a wrong amount.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

import pandas as pd  # type: ignore
from modules.money_chat.local_model import AVERAGE, TOTAL
from modules.money_chat.question import Period
from modules.money_chat.semantic import Metric, Query, SemanticLayer
from modules.money_chat.understand import Request
from utils.formatting import money
from utils.marts import read_mart

SHOW_LABELS = {
    "month": "Month", "year": "Year", "category": "Category", "fund": "Fund",
    "source": "Source", "payer": "Payer", "trip": "Trip",
    "travel_category": "Travel category", "account_name": "Account",
}
ZERO = Decimal(0)


class NoAnswer(RuntimeError):
    """The database could not be read (read_mart already said why)."""


@dataclass
class Answer:
    title: str                     # "Regular spending, average per month"
    about: str                     # "2025 · Grocery"
    values: list[tuple[str, str]]  # (period, amount), one per period
    change: str | None = None      # "+$120.00 (+4.10%)" when two periods are compared
    lines: list[str] = field(default_factory=list)
    table: pd.DataFrame | None = None
    percent: bool = False
    count: bool = False
    text_table: bool = False       # the cells are already formatted
    page: str | None = None
    meaning: str = ""
    sql: list[str] = field(default_factory=list)


def format_value(value, kind: str) -> str:
    if value is None:
        return "no data"
    if kind == "percent":
        return f"{float(value) * 100:.2f}%"
    return f"{int(value)}" if kind == "count" else money(value)


class Reader:
    """Asks the semantic layer and keeps the SQL it ran, to show it."""

    def __init__(self, layer: SemanticLayer, read=read_mart):
        self.layer, self._read, self.sql = layer, read, []

    def frame(self, metrics: list[str], filters: dict, period: Period,
              group_by: str | None = None) -> pd.DataFrame:
        """One row per group (or one row); columns = the metric names, plus
        "group" when grouped."""
        sql = self.layer.sql(Query(tuple(metrics), group_by, tuple(filters.items()),
                                   period.start, period.end))
        self.sql.append(sql)
        df = self._read(sql)
        if df is None:
            raise NoAnswer("The report views could not be read.")
        if group_by:
            df = df.rename(columns={
                self.layer.metrics[metrics[0]].dimensions[group_by]: "group"})
        return df.astype(object).where(df.notna(), None)

    def values(self, metrics: list[str], filters: dict, period: Period) -> dict:
        """{metric: value} for the whole period. A metric with sum_of is worked
        out per fund first, then added up."""
        out = {}
        plain = [m for m in metrics if not self.layer.metrics[m].sum_of]
        if plain:
            df = self.frame(plain, filters, period)
            out = df.iloc[0].to_dict() if len(df) else {}
        for name in metrics:
            part = self.layer.metrics[name].sum_of
            if part:
                out[name] = sum((v or ZERO for v in
                                 self.frame([name], filters, period, part)[name]), ZERO)
        return {m: out.get(m) for m in metrics}


def _details(layer: SemanticLayer, metric: Metric, needs: set[str]) -> list[str]:
    """The details that know the same names (a category, a fund)."""
    return [d for d in metric.details if needs <= set(layer.metrics[d].dimensions)]


def _group_label(value, show: str) -> str:
    if show in ("month", "year") and value is not None:
        return pd.Timestamp(value).strftime("%Y-%m" if show == "month" else "%Y")
    return "(none)" if value is None else str(value)


def _table(reader: Reader, metric: Metric, request: Request) -> pd.DataFrame:
    """A list: one line per group, biggest first (months and years in order)."""
    layer, show = reader.layer, request.show
    several = len(request.periods) > 1
    details = [] if several else _details(layer, metric, {*request.filters, show})
    # Two years by month: January beside January.
    side_by_side = several and show == "month" and all(
        p.start and p.end and p.start.year == p.end.year for p in request.periods)

    def group_label(value) -> str:
        return pd.Timestamp(value).strftime("%m %b") if side_by_side else _group_label(value, show)

    columns: dict[str, dict] = {}
    for period in request.periods:
        df = reader.frame([metric.name, *details], request.filters, period, show)
        for name in [metric.name, *details]:
            label = period.label if several else layer.metrics[name].label
            columns[label] = {group_label(g): v for g, v in zip(df["group"], df[name])}
    groups = list(dict.fromkeys(g for column in columns.values() for g in column))
    # A group no column has money for (a fund never used) says nothing.
    groups = [g for g in groups if any(column.get(g) for column in columns.values())]
    first = next(iter(columns.values()))
    if show in ("month", "year"):
        groups.sort()
    else:
        groups.sort(key=lambda g: (-(first.get(g) or ZERO), g))
    blank = None if metric.format == "percent" else ZERO
    return pd.DataFrame({SHOW_LABELS[show]: groups, **{
        label: [float(v) if (v := column.get(g, blank)) is not None else None for g in groups]
        for label, column in columns.items()}})


def _change(now, before, kind: str) -> str | None:
    if now is None or before is None:
        return None
    diff = Decimal(str(now)) - Decimal(str(before))
    if kind == "percent":
        return f"{float(diff) * 100:+.2f} points"
    text = f"{int(diff):+d}" if kind == "count" else ("+" if diff >= 0 else "") + money(diff)
    return text + (f" ({diff / abs(Decimal(str(before))) * 100:+.2f}%)" if before else "")


def answer(request: Request, layer: SemanticLayer, read=read_mart) -> Answer:
    metric = layer.metrics[request.metric]
    reader = Reader(layer, read)
    periods = request.periods if metric.has_period else (Period("today"),)
    request = Request(request.metric, request.show, periods, request.filters)
    details = _details(layer, metric, set(request.filters))
    values, lines = [], []
    for period in periods:
        found = reader.values([metric.name, *details], request.filters, period)
        divide = 1
        if request.show == AVERAGE:
            divide = reader.values(["months_with_data"], {}, period)["months_with_data"] or 1
            found = {name: v / divide if v is not None and layer.metrics[name].format == "money"
                     else v for name, v in found.items()}
        values.append(found[metric.name])
        if len(periods) == 1:
            share = metric.share_of_earning
            earning = (reader.values(["monthly_earning"], {}, period)["monthly_earning"]
                       if share in details else None)
            for name in details:
                line = f"{layer.metrics[name].label}: {format_value(found[name], layer.metrics[name].format)}"
                if name == share and earning and found[name] is not None:
                    line += f" ({found[name] * divide / earning * 100:.2f}% of monthly earning)"
                lines.append(line)
            if request.show == AVERAGE:
                lines.append(f"Months counted: {int(divide)}")
    names = [", ".join(v) for v in request.filters.values()]
    label = metric.label
    if metric.name == "category_spending" and "category" in request.filters:  # "Grocery spending"
        label = f"{', '.join(request.filters['category'])} spending"
        names = [", ".join(v) for name, v in request.filters.items() if name != "category"]
    return Answer(
        title=label + (", average per month" if request.show == AVERAGE else ""),
        about=" · ".join([" vs ".join(p.label for p in periods), *names]),
        values=[(p.label, format_value(v, metric.format)) for p, v in zip(periods, values)],
        change=_change(values[1], values[0], metric.format) if len(values) == 2 else None,
        lines=lines,
        table=(_table(reader, metric, request)
               if request.show not in (TOTAL, AVERAGE) else None),
        percent=metric.format == "percent", count=metric.format == "count",
        page=metric.page, meaning=metric.description, sql=reader.sql,
    )
