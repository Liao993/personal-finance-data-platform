"""A card's worked example: the rule filled in with your own numbers.

The numbers come from the same dbt metrics as every other answer; the card only
says which ones to add and subtract.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

import pandas as pd  # type: ignore
from modules.money_chat.answer import Reader, format_value
from modules.money_chat.knowledge import Card
from modules.money_chat.question import Period
from modules.money_chat.semantic import SemanticLayer
from utils.marts import read_mart

SIGNS = {"+": "plus", "-": "minus", "=": "equals"}


@dataclass
class Explanation:
    card: Card
    periods: tuple[Period, ...] = ()
    names: str = ""                      # "Grocery": what the numbers are filtered on
    table: pd.DataFrame | None = None
    stories: list[str] = field(default_factory=list)
    sql: list[str] = field(default_factory=list)


def gaps(card: Card, values: dict) -> list[Decimal]:
    """For each "=" line, what the lines above add up to minus its own number."""
    total, found = Decimal(0), []
    for sign, name in card.sum:
        value = Decimal(str(values[name] or 0))
        if sign == "=":
            found.append(total - value)
        else:
            total += value if sign == "+" else -value
    return found


def explain(card: Card, periods: tuple[Period, ...], layer: SemanticLayer, filters: dict | None = None,
            read=read_mart) -> Explanation:
    """The card with one column of numbers per period."""
    if not card.metrics:
        return Explanation(card)
    filters = filters or {}
    if not any(layer.metrics[name].has_period for name in card.metrics):
        periods = (Period("today"),)
    reader = Reader(layer, read)
    values = [reader.values(card.metrics, filters, period) for period in periods]
    shown = [{name: format_value(v[name], layer.metrics[name].format) for name in card.metrics}
             for v in values]
    lines = [*card.sum, *(("", name) for name in card.also)]
    table = pd.DataFrame({
        "": [SIGNS.get(sign, "also") for sign, _ in lines],
        "Amount": [layer.metrics[name].label for _, name in lines],
        **{period.label: [s[name] for _, name in lines] for period, s in zip(periods, shown)}})
    stories = [card.story.format(period=period.label, **s)
               for period, s in zip(periods, shown)] if card.story else []
    names = ", ".join(n for values in filters.values() for n in values)
    return Explanation(card, periods, names, table if lines else None, stories, reader.sql)
