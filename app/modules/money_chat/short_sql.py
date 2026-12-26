"""How a number's SQL is built: the steps in words, and a short query you could
write yourself.

MetricFlow's own query is right but long. Both texts here are filled in from the
same definitions it uses (semantic_layer.yml, as dbt compiled it), so they follow
a changed rule by themselves. The short query is only shown, never used for an
answer; `chat-check` runs it for every number and compares the two.
"""
from __future__ import annotations

import datetime as dt
import json
import re
from dataclasses import dataclass
from functools import lru_cache

from modules.money_chat.question import Period
from modules.money_chat.semantic import manifest_path

# What one row is, for the views the metrics read.
ROWS = {
    "sem_money_parts": "one row per month and kind of money, named in the column `part`",
    "sem_travel": "one row per travel expense",
    "mart_current_saving_balances": "today's balance, one row per fund and account",
}
_CASE = re.compile(r"CASE WHEN (.+?) THEN (\w+) ELSE 0 END", re.IGNORECASE)
_DIMENSION = re.compile(r"\{\{\s*Dimension\('(\w+?)__(\w+)'\)\s*\}\}")
_WORD = re.compile(r"\b[a-z]\w*\b")


class NotShort(ValueError):
    """There is no short query for this, for example because it needs several tables."""


@dataclass(frozen=True)
class Built:
    steps: list[str]
    sql: str


def literal(value) -> str:
    """A value as it is typed in SQL. For showing a query, not for running one."""
    if isinstance(value, (list, tuple)):
        return "ARRAY[" + ", ".join(map(literal, value)) + "]"
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return f"{value:g}" if isinstance(value, float) and value < 1e6 else str(value)
    return "'" + str(value).replace("'", "''") + "'"


class Builder:
    def __init__(self, manifest: dict):
        self.metrics = {m["name"]: m for m in manifest["metrics"]}
        self.models = manifest["semantic_models"]
        self.measures = {measure["name"]: (model, measure) for model in self.models
                         for measure in model["measures"]}

    def has_period(self, name: str) -> bool:
        """False for a balance, which is always today's."""
        model = self._measure(self._simple(name)[0])[0]
        time = self._dimension(model, model["defaults"]["agg_time_dimension"])
        return "CURRENT_DATE" not in (time["expr"] or "")

    def _label(self, name: str) -> str:
        return self.metrics[name].get("label") or name

    def _parts(self, name: str) -> list[str]:
        """The metrics this one is worked out from directly."""
        params = self.metrics[name]["type_params"]
        if params["numerator"]:
            return [params["numerator"]["name"], params["denominator"]["name"]]
        return [m["name"] for m in params["metrics"] or []]

    def _simple(self, name: str) -> list[str]:
        """The metrics at the bottom: plain sums of one table."""
        parts = self._parts(name)
        return list(dict.fromkeys(s for p in parts for s in self._simple(p))) if parts else [name]

    def _measure(self, name: str) -> tuple[dict, dict]:
        return self.measures[self.metrics[name]["type_params"]["measure"]["name"]]

    def _expression(self, name: str) -> str:
        params, parts = self.metrics[name]["type_params"], self._parts(name)
        if not parts:
            _, measure = self._measure(name)
            inside = measure["expr"] or measure["name"]
            return f"COUNT(DISTINCT {inside})" if measure["agg"] == "count_distinct" else f"SUM({inside})"
        if params["numerator"]:
            top, bottom = (self._expression(p) for p in parts)
            top = f"({top})" if len(self._parts(parts[0])) > 1 else top
            return f"{top}\n    / NULLIF({bottom}, 0)"
        inner = {p: self._expression(p) if len(self._parts(p)) < 2 else f"({self._expression(p)})" for p in parts}
        found = _WORD.sub(lambda m: inner.get(m[0], m[0]), params["expr"])
        return re.sub(r" ([+-]) (?=SUM|\()", r"\n    \1 ", found)

    def _formula(self, name: str) -> str | None:
        """"Regular spending = Housing + Non-housing spending"."""
        params, parts = self.metrics[name]["type_params"], self._parts(name)
        if not parts:
            return None
        if params["numerator"]:
            said = f"{self._label(parts[0])} ÷ {self._label(parts[1])}"
        elif "(" in params["expr"]:
            said = "`" + params["expr"] + "`"
        else:
            said = _WORD.sub(lambda m: self._label(m[0]) if m[0] in parts else m[0], params["expr"])
        return f"{self._label(name)} = {said}"

    def _dimension(self, model: dict, name: str) -> dict:
        found = next((d for d in model["dimensions"] if d["name"] == name), None)
        if found is None:
            raise NotShort(name)
        return found

    def _source(self, simple: list[str]) -> tuple[dict, str, str | None, str | None]:
        """(semantic model, table, join, the metric's own filter)."""
        models = [self._measure(s)[0] for s in simple]
        if len({m["node_relation"]["alias"] for m in models}) > 1:
            raise NotShort("more than one table")
        filters = {json.dumps(self.metrics[s].get("filter")) for s in simple}
        if len(filters) > 1:
            raise NotShort("different filters")
        relation = models[0]["node_relation"]
        table = f"{relation['schema_name']}.{relation['alias']}"
        own = json.loads(filters.pop())
        if not own:
            return models[0], table, None, None
        text = " AND ".join(f["where_sql_template"].strip() for f in own["where_filters"])
        join = None
        for entity, _ in _DIMENSION.findall(text):
            if entity == models[0]["primary_entity"]:
                continue
            other = next(m for m in self.models if m is not models[0]
                         and any(e["name"] == entity and e["type"] == "primary" for e in m["entities"]))
            column = next(e["expr"] for e in models[0]["entities"] if e["name"] == entity)
            join = f"JOIN {relation['schema_name']}.{other['node_relation']['alias']} USING ({column})"
        return models[0], table, join, _DIMENSION.sub(lambda m: m[2], text)

    def build(self, names: list[str], period: Period, filters: dict | None = None, group_by: str | None = None,
              sum_of: str | None = None) -> Built:
        """The numbers ``names`` for one period. ``sum_of``: worked out per fund first."""
        if group_by == "year" and period.start and (period.start.month, period.end.month) != (1, 12):
            raise NotShort("a list by year always has whole years")
        simple = list(dict.fromkeys(s for n in names for s in self._simple(n)))
        model, table, join, own = self._source(simple)
        columns = [f"{self._expression(n)} AS {n}" for n in names]
        where, said = [own] if own else [], []
        if period.start or period.end:
            time = self._dimension(model, model["defaults"]["agg_time_dimension"])
            day = time["expr"] or time["name"]
            where.append(f"{day} BETWEEN {literal(period.start or dt.date(1900, 1, 1))} "
                         f"AND {literal(period.end or dt.date(2999, 12, 31))}")
            said.append(period.label)
        for name, values in (filters or {}).items():
            column = next((d for s in simple for d in self._measure(s)[0]["dimensions"] if d["name"] == name), None)
            if column is None:
                raise NotShort(name)
            where.append(f"{column['expr'] or name} IN ({', '.join(map(literal, values))})")
            said.append(", ".join(values))
        by = sum_of or group_by
        if by in ("month", "year"):
            time = self._dimension(model, model["defaults"]["agg_time_dimension"])
            columns.insert(0, f"DATE_TRUNC('{by}', {time['expr'] or time['name']}) AS {by}")
        elif by:
            columns.insert(0, by)
        lines = ["SELECT", ",\n".join("  " + c.replace("\n", "\n  ") for c in columns), f"FROM {table}"]
        lines += [join] if join else []
        lines += ["WHERE " + "\n  AND ".join(where)] if where else []
        lines += ["GROUP BY 1", "ORDER BY 1"] if by else []
        sql = "\n".join(lines)
        if sum_of and not group_by:
            inner = "\n".join("  " + line for line in sql.replace("\nORDER BY 1", "").split("\n"))
            sql = "SELECT " + ", ".join(f"SUM({n}) AS {n}" for n in names) + f"\nFROM (\n{inner}\n) AS per_{sum_of}"
        return Built(self._steps(names, simple, table, join, own, said, group_by, sum_of), sql)

    def _steps(self, names, simple, table, join, own, said, group_by, sum_of) -> list[str]:
        view = table.split(".")[-1]
        steps = [f"**Choose the table.** `{view}` is a dbt view with "
                 f"{ROWS.get(view, 'the rows this number needs')}." + (
                     f" It is joined to `{join.split()[1].split('.')[-1]}` to know each fund's type." if join else "")]
        keep = [*([f"`{own}`"] if own else []), *said]
        steps.append("**Keep the rows you need (`WHERE`).** " + (
            "Only " + " and ".join(keep) + "." if keep else "Nothing to leave out here: every date counts."))
        picks = []
        for name in simple:
            _, measure = self._measure(name)
            case = _CASE.search(measure["expr"] or "")
            count = measure["agg"] == "count_distinct"
            picks.append(f"{self._label(name)}: " + (
                f"count each different `{measure['expr']}` once" if count else
                f"add `{case[2]}` where `{case[1]}`" if case else f"add `{measure['expr'] or measure['name']}`"))
        steps.append("**Pick and add the money (`SUM`).** " + "; ".join(picks) + "."
                     + (" `CASE WHEN` counts a row that does not match as 0." if any(
                         _CASE.search(self._measure(s)[1]["expr"] or "") for s in simple) else ""))
        formulas = [f for name in names for part in self._chain(name) if (f := self._formula(part))]
        if formulas:
            steps.append("**Combine the parts.** " + "; ".join(dict.fromkeys(formulas)) + ".")
        if sum_of and not group_by:
            steps.append(f"**Do it per {sum_of} first (`GROUP BY`)**, then add those rows up.")
        if group_by:
            steps.append(f"**Give each {group_by.replace('_', ' ')} its own row (`GROUP BY`).**")
        return steps

    def _chain(self, name: str) -> list[str]:
        """The metric's parts that are formulas themselves, inner ones first."""
        return [*(c for p in self._parts(name) for c in self._chain(p)), name]


@lru_cache(maxsize=1)
def _load(path: str, modified: float) -> Builder:
    with open(path, encoding="utf-8") as file:
        return Builder(json.load(file))


def get_builder() -> Builder:
    path = manifest_path()
    return _load(str(path), path.stat().st_mtime)


# --- answers that are not a metric ---------------------------------------------

def shown_record_sql(sql: str, params: list, columns) -> str:
    """The record search as you would type it: fewer columns, values filled in."""
    # The main FROM is the one outside all brackets; the others belong to extra columns.
    start = next(m.start() for m in re.finditer(r" FROM ", sql)
                 if sql.count("(", 0, m.start()) == sql.count(")", 0, m.start()))
    rest = sql[start:]
    values = iter(params[len(params) - rest.count("%s"):])
    rest = re.sub(r"%s", lambda _: literal(next(values)), rest).replace("%%", "%")
    rest = re.sub(r" (WHERE|ORDER BY|AND) ", lambda m: ("\n  " if m[1] == "AND" else "\n") + m[1] + " ", rest)
    return "SELECT " + ", ".join(columns) + "\n" + rest.strip()
