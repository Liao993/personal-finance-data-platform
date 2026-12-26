"""Save an answer as JSON and read it back, to keep a conversation in the database.

Only the classes listed here are ever made from saved text (unlike pickle, which
runs code). An answer saved by an older version that no longer fits is shown as
a short text instead.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import fields, is_dataclass
from decimal import Decimal

import pandas as pd  # type: ignore
from modules.money_chat.answer import Answer
from modules.money_chat.conversation import CardRequest
from modules.money_chat.forecast import ForecastRequest
from modules.money_chat.knowledge import Card
from modules.money_chat.market import MarketRequest
from modules.money_chat.portfolio import PortfolioRequest
from modules.money_chat.question import Period
from modules.money_chat.records import RecordRequest
from modules.money_chat.stocks import StockRequest
from modules.money_chat.understand import Request
from modules.money_chat.worked import Explanation

KIND = "$kind"
CLASSES = {c.__name__: c for c in (Answer, Card, CardRequest, Explanation, ForecastRequest, MarketRequest, Period, PortfolioRequest,
                                   RecordRequest, Request, StockRequest)}
OLD = "This answer was saved by an older version of the app. Ask again to see it."


def to_json(value):
    if is_dataclass(value) and type(value).__name__ in CLASSES:
        return {KIND: type(value).__name__,
                **{f.name: to_json(getattr(value, f.name)) for f in fields(value)}}
    if isinstance(value, pd.DataFrame):
        return {KIND: "table", "columns": [str(c) for c in value.columns],
                "rows": [[to_json(v) for v in row] for row in value.itertuples(index=False)]}
    if isinstance(value, tuple):
        return {KIND: "tuple", "items": [to_json(v) for v in value]}
    if isinstance(value, dict):
        return {str(k): to_json(v) for k, v in value.items()}
    if isinstance(value, list):
        return [to_json(v) for v in value]
    if isinstance(value, dt.date):
        return {KIND: "date", "day": value.isoformat()}
    if isinstance(value, Decimal):
        return {KIND: "decimal", "number": str(value)}
    if isinstance(value, float) and value != value:  # not a number: JSON has none
        return None
    if value is None or isinstance(value, (str, bool, int, float)):
        return value
    raise TypeError(f"Can't save a {type(value).__name__}")


def from_json(value):
    if isinstance(value, list):
        return [from_json(v) for v in value]
    if not isinstance(value, dict):
        return value
    kind = value.get(KIND)
    if kind is None:
        return {k: from_json(v) for k, v in value.items()}
    if kind == "table":
        return pd.DataFrame([[from_json(v) for v in row] for row in value["rows"]],
                            columns=value["columns"])
    if kind == "tuple":
        return tuple(from_json(v) for v in value["items"])
    if kind == "date":
        return dt.date.fromisoformat(value["day"])
    if kind == "decimal":
        return Decimal(value["number"])
    return CLASSES[kind](**{k: from_json(v) for k, v in value.items() if k != KIND})


def read_entry(content: dict) -> dict:
    """A chat entry ({"text"} or {"answer" / "card", "request"}) from the database."""
    try:
        return from_json(content)
    except (KeyError, TypeError, ValueError):
        return {"text": OLD}
