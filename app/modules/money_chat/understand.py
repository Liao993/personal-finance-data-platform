"""Turn a question into a Request: rules read the dates and names, the local
model picks the metric, and each narrows what the other may answer."""
from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field, replace

from modules.money_chat.local_model import NONE, TOTAL, Choice, shows
from modules.money_chat.question import (
    ALL_YEARS,
    Names,
    Period,
    is_follow_up,
    read_names,
    read_periods,
    read_show,
)
from modules.money_chat.semantic import Metric


@dataclass(frozen=True)
class Request:
    metric: str
    show: str = TOTAL
    periods: tuple[Period, ...] = (ALL_YEARS,)
    filters: dict[str, tuple[str, ...]] = field(default_factory=dict)


def allowed_choices(question: str, metrics: dict[str, Metric], filters: dict, show: str | None) -> list[Choice]:
    """Metrics that know every name in the question (groceries -> a metric with
    categories), list a word it uses, and can be shown the way it asks. A rule that leaves nothing
    is dropped, the last one first."""
    every = [Choice(m.name, s) for m in metrics.values() if m.ask for s in shows(m)]
    text = question.lower()
    said = {w for m in metrics.values() for w in m.words if re.search(rf"\b{re.escape(w)}", text)}
    checks = [lambda c: bool(said & set(metrics[c.metric].words))] if said else []
    checks += [lambda c, dim=dim: dim in metrics[c.metric].ask_by for dim in filters]
    if show:
        checks.append(lambda c: c.show == show)
    left = every
    for check in checks:
        left = [c for c in left if check(c)] or left
    return [Choice(NONE, TOTAL), *left]


def _one_line_each(show: str, periods: tuple[Period, ...]) -> bool:
    """A list per month or year would only repeat the periods asked for:
    "2024 vs 2025" by year, or one month by month."""
    if show not in ("month", "year") or not periods or periods == (ALL_YEARS,):
        return False
    first, last = min(p.start for p in periods), max(p.end for p in periods)
    return len(periods) > 1 or first.year == last.year and (
        show == "year" or first.month == last.month)


def understand(question: str, metrics: dict[str, Metric], names: Names, pick,
               today: dt.date, before: Request | None = None) -> Request | None:
    """None when the question is not about a number the app has. ``pick``
    chooses one of the allowed choices (MetricPicker.pick)."""
    filters = read_names(question, names)
    periods = tuple(read_periods(question, today))
    show = read_show(question)
    if before and is_follow_up(question) and (filters or periods or show):
        known = metrics[before.metric].ask_by
        if all(dim in known for dim in filters) and (show is None or show in shows(metrics[before.metric])):
            return replace(before, periods=periods or before.periods,
                           filters=before.filters | filters, show=show or before.show)
    choice = pick(question, allowed_choices(question, metrics, filters, show))
    if choice.metric == NONE:
        return None
    metric = metrics[choice.metric]
    if _one_line_each(choice.show, periods):
        choice = replace(choice, show=TOTAL)
    return Request(
        choice.metric, choice.show, periods or (ALL_YEARS,),
        {dim: values for dim, values in filters.items() if dim in metric.ask_by},
    )
