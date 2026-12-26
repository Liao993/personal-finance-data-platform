"""The metrics of semantic_layer.yml, and the SQL MetricFlow writes for them.

dbt writes the semantic layer to target/semantic_manifest.json each time it
runs. MetricFlow (open source, no dbt Cloud) reads that file and turns a Query
into SQL, so neither the model nor this app ever writes SQL.
"""
from __future__ import annotations

import datetime as dt
import os
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

PROJECT_DIR = Path(os.environ.get("DBT_PROJECT_DIR")
                   or Path(__file__).resolve().parents[3] / "dbt" / "budget_project")

# What you can group or filter by. MetricFlow writes the semantic model's entity
# in front (spending__category, fund_flow__fund), which _metric() looks up.
DIMENSIONS = ("category", "fund", "source", "payer", "trip", "travel_category", "account_name")
PERIODS = {"month": "metric_time__month", "year": "metric_time__year"}


class SemanticLayerMissing(RuntimeError):
    """dbt has not written the semantic layer yet."""


@dataclass(frozen=True)
class Metric:
    name: str
    label: str
    description: str
    ask: str | None
    group: str
    page: str | None
    details: tuple[str, ...]
    format: str
    sum_of: str | None
    words: tuple[str, ...]
    share_of_earning: str | None
    dimensions: dict[str, str]  # short name -> MetricFlow name
    leave_out: tuple[str, ...]  # dimensions no question should pick here
    formula: tuple[tuple[str, str], ...] = ()  # (+ or -, metric) when it is a plain sum
    ratio: tuple[str, str] | None = None       # (metric, divided by metric)

    @property
    def ask_by(self) -> list[str]:
        """What a question may filter or list by."""
        return sorted(d for d in self.dimensions if d not in self.leave_out)

    @property
    def has_period(self) -> bool:
        """Balances are today's; everything else can be asked per month or year."""
        return "month" in self.dimensions


@dataclass(frozen=True)
class Query:
    """One question for the semantic layer. Dates are the first and last day."""

    metrics: tuple[str, ...]
    group_by: str | None = None
    filters: tuple[tuple[str, tuple[str, ...]], ...] = ()
    start: dt.date | None = None
    end: dt.date | None = None


class _PostgresClient:
    """All MetricFlow needs to write SQL. It never gets a connection."""

    def __init__(self):
        from metricflow.protocols.sql_client import SqlEngine
        from metricflow.sql.render.postgres import PostgresSQLSqlPlanRenderer
        self.sql_engine_type = SqlEngine.POSTGRES
        self.sql_plan_renderer = PostgresSQLSqlPlanRenderer()


def _formula(metric) -> tuple[tuple[str, str], ...]:
    """"a + b - c" of a derived metric as signs and names; empty for anything else."""
    expr = (metric.type_params.expr or "").replace(" ", "")
    if not metric.type_params.metrics or not re.fullmatch(r"\w+([+-]\w+)+", expr):
        return ()
    return tuple((sign or "+", name) for sign, name in re.findall(r"([+-]?)(\w+)", expr))


def manifest_path() -> Path:
    return PROJECT_DIR / "target" / "semantic_manifest.json"


class SemanticLayer:
    def __init__(self, manifest_json: str, order: list[str] | None = None):
        from metricflow.engine.metricflow_engine import MetricFlowEngine
        from metricflow_semantics.model.dbt_manifest_parser import (
            parse_manifest_from_dbt_generated_manifest,
        )
        from metricflow_semantics.model.semantic_manifest_lookup import (
            SemanticManifestLookup,
        )

        manifest = parse_manifest_from_dbt_generated_manifest(manifest_json)
        if not manifest.metrics:
            raise SemanticLayerMissing("The semantic layer has no metrics.")
        self._engine = MetricFlowEngine(SemanticManifestLookup(manifest), _PostgresClient())
        place = {name: i for i, name in enumerate(order or [])}
        self.metrics = {metric.name: self._metric(metric) for metric in
                        sorted(manifest.metrics, key=lambda m: place.get(m.name, len(place)))}

    def _metric(self, metric) -> Metric:
        meta = (metric.config.meta if metric.config else None) or {}
        found = {d.granularity_free_dunder_name
                 for d in self._engine.simple_dimensions_for_metrics([metric.name])}
        names = {short: full for full in sorted(found)
                 if (short := full.rpartition("__")[2]) in DIMENSIONS}
        params = metric.type_params
        if "account_name" not in names:  # balances are today's, they have no period
            names |= PERIODS
        return Metric(
            name=metric.name, label=metric.label or metric.name,
            description=" ".join((metric.description or "").split()),
            ask=meta.get("ask"), group=meta.get("group", ""), page=meta.get("page"),
            details=tuple(meta.get("details", ())), format=meta.get("format", "money"),
            sum_of=meta.get("sum_of"),
            words=tuple(meta.get("words", ())),
            share_of_earning=meta.get("share_of_earning"), dimensions=names,
            leave_out=tuple(meta.get("leave_out", ())), formula=_formula(metric),
            ratio=(params.numerator.name, params.denominator.name) if params.numerator else None,
        )

    def sql(self, query: Query) -> str:
        from metricflow.engine.metricflow_engine import MetricFlowQueryRequest

        names = self.metrics[query.metrics[0]].dimensions
        where = [f"{{{{ Dimension('{names[dim]}') }}}} IN ({_literals(values)})"
                 for dim, values in query.filters]
        request = MetricFlowQueryRequest.create(
            metric_names=list(query.metrics),
            group_by_names=[names[query.group_by]] if query.group_by else None,
            where_constraints=where or None,
            time_constraint_start=_midnight(query.start), time_constraint_end=_midnight(query.end),
        )
        return self._engine.explain(request).sql_statement.sql


def _midnight(day: dt.date | None) -> dt.datetime | None:
    return dt.datetime(day.year, day.month, day.day) if day else None


def _literals(values) -> str:
    """Names from your own lists as SQL text. MetricFlow reads filters as a
    template, so a name with { or } can't be used."""
    for value in values:
        if "{" in value or "}" in value:
            raise ValueError(f"This name can't be used as a filter: {value}")
    return ", ".join("'" + value.replace("'", "''") + "'" for value in values)


def _written_order() -> list[str]:
    """The metrics in the order of semantic_layer.yml. dbt writes them in another
    order after a partial parse, and the local model picks worse from a mixed-up list."""
    file = PROJECT_DIR / "models" / "semantic" / "semantic_layer.yml"
    return [m["name"] for m in yaml.safe_load(file.read_text())["metrics"]] if file.exists() else []


@lru_cache(maxsize=1)
def _load(path: str, modified: float) -> SemanticLayer:
    return SemanticLayer(Path(path).read_text(), _written_order())


def get_semantic_layer() -> SemanticLayer:
    """The current layer; read again when dbt has written a newer file."""
    path = manifest_path()
    if not path.exists():
        raise SemanticLayerMissing(f"{path} does not exist.")
    return _load(str(path), path.stat().st_mtime)
