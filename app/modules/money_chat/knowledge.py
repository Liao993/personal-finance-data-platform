"""Explanations: how a number is calculated, how to use the app, investing ideas.

The answers are written by hand in knowledge/*.yml. A small model on this computer
only finds the card whose questions mean the same as yours (search by meaning), and
the card is shown word for word with its source. Nothing is written by an AI, and
when no card is close enough the chat says it does not know.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path

import numpy as np  # type: ignore
import yaml
from modules.money_chat.semantic import Metric, get_semantic_layer, manifest_path
from utils.local_model import TextMatcher

MODEL_DIR = Path(os.environ.get("CHAT_SEARCH_MODEL_DIR", "/models/explanation-finder"))
FOLDER = Path(__file__).parent / "knowledge"
# How alike a question and a card must be (1 = the same words). In the test questions
# topics outside the app score up to 0.60 and other money questions up to 0.74.
CLOSE = 0.68       # when the question asks for an explanation
LIKELY = 0.78      # when no number fits the question either
VERY_CLOSE = 0.90  # before the numbers are tried

# "How is ... calculated", "what does ... mean": the question asks for an explanation.
_EXPLAIN = re.compile(
    r"\bwhat (does|do) .* do\b|\b(explain|mean(s|ing)?|definition|difference between|what counts|what happens|what do you count)\b"
    r"|^(so |and |but |please |hi,? )*(can|could|would|will)? ?(you )?(please )?(tell me |show me )?(\w+ )?"
    r"(how (do|does|can|could|should|to)|where (do|can|should|is|are)|why|do you|can i)\b"
    r"|\bshould\b|\b(counted|included) (as|in)\b|^are my .* in\b|\bis it (better|good|bad|worth)\b"
    r"|\bhow\b.*\b(calculat\w*|comput\w*|work(s|ed)? out|figured out|count(s|ed)?|record\w*|decid\w*"
    r"|determin\w*|adds? up|come from|split)\b")
# "What is rebalancing?" is an explanation, "What is my saving?" a number.
_WHAT_IS = re.compile(r"^what('s| is| are) ")
_A_NUMBER = re.compile(r"\b(my|i|how (much|many|big|often)|total|average|balance|20\d\d|last|this|each"
                       r"|every|per|by|today|now)\b")


@dataclass(frozen=True)
class Card:
    id: str
    title: str
    ask: tuple[str, ...]
    answer: str
    source: str
    page: str | None = None
    link: str | None = None
    sum: tuple[tuple[str, str], ...] = ()
    also: tuple[str, ...] = ()
    story: str = ""
    all_years: bool = False

    @property
    def result(self) -> str | None:
        """The number the example ends with."""
        return self.sum[-1][1] if self.sum else self.also[-1] if self.also else None

    @property
    def metrics(self) -> list[str]:
        """Every number of the worked example, once."""
        return list(dict.fromkeys([*(name for _, name in self.sum), *self.also,
                                   *(n for n in re.findall(r"{(\w+)}", self.story) if n != "period")]))


def read_cards(folder: Path = FOLDER) -> list[Card]:
    return [Card(**{**item, "ask": tuple(item["ask"]), "also": tuple(item.get("also", ())),
                    "sum": tuple((sign, name) for sign, name in item.get("sum", ()))})
            for file in sorted(folder.glob("*.yml")) for item in yaml.safe_load(file.read_text())]


def metric_card(metric: Metric) -> Card:
    """The explanation of a metric without a card of its own: its dbt description
    and its formula, so a new metric can be explained from the day it exists."""
    label = metric.label[0].lower() + metric.label[1:]
    story = ("In {period}: {%s} ÷ {%s} = **{%s}**." % (*metric.ratio, metric.name)
             if metric.ratio else "")
    lines = metric.formula + (("=", metric.name),) if metric.formula else ()
    return Card(
        id=f"metric {metric.name}", title=f"How {label} is calculated",
        ask=(f"How is {label} calculated?",), answer=metric.description,
        source="The number's definition in dbt (semantic_layer.yml)", sum=lines,
        also=() if lines or metric.ratio else (*metric.details, metric.name), story=story,
        all_years=not metric.has_period)


def all_cards(metrics: dict[str, Metric]) -> list[Card]:
    """The written cards, plus one for every number they do not work out."""
    written = [replace(card, ask=(*card.ask, f"How is {metrics[card.result].label} calculated?"))
               if card.result in metrics else card for card in read_cards()]
    known = {card.result for card in written}
    return written + [metric_card(m) for m in metrics.values() if m.ask and m.name not in known]


def card_for(metric: Metric, filters: dict, cards: list[Card], metrics: dict[str, Metric]) -> Card:
    """The card that explains a number you just got, with the same names filtered."""
    for card in cards:
        if card.result == metric.name and fits(card, filters, metrics):
            return card
    return metric_card(metric)


def fits(card: Card, filters: dict, metrics: dict[str, Metric]) -> bool:
    """Every number of the example can be asked for these names (a fund, a category)."""
    return all(dim in metrics[name].dimensions for name in card.metrics for dim in filters)


class Finder:
    """The cards, and for each way to ask for one where it lies in meaning."""

    def __init__(self, cards: list[Card], matcher):
        self.cards = cards
        self._matcher = matcher
        rows = [(card, text) for card in cards for text in (card.title, *card.ask)]
        self._cards = [card for card, _ in rows]
        self._vectors = matcher.vectors([text for _, text in rows])

    def closest(self, question: str, most: int = 3) -> list[tuple[Card, float]]:
        """The best cards and how close they are, best first."""
        scores = self._vectors @ self._matcher.vectors([question])[0]
        found: dict[str, tuple[Card, float]] = {}
        for i in np.argsort(-scores):
            found.setdefault(self._cards[i].id, (self._cards[i], float(scores[i])))
            if len(found) == most:
                break
        return list(found.values())


@lru_cache(maxsize=1)
def _matcher() -> TextMatcher:
    return TextMatcher(MODEL_DIR)


@lru_cache(maxsize=1)
def _finder(modified: float) -> Finder:
    return Finder(all_cards(get_semantic_layer().metrics), _matcher())


def get_finder() -> Finder:
    """Built once; again after dbt or a card changed."""
    return _finder(max(p.stat().st_mtime for p in (manifest_path(), *FOLDER.glob("*.yml"))))


def note_cards(notes: list[tuple[int, str, str]]) -> tuple[Card, ...]:
    """Your own notes (id, title, text), found and shown like the written cards."""
    return tuple(Card(f"note {i}", title, (title,), text, "Your own note") for i, title, text in notes)


@lru_cache(maxsize=2)
def _note_finder(cards: tuple[Card, ...]) -> Finder:
    return Finder(list(cards), _matcher())


def closest_with_notes(question: str, notes: tuple[Card, ...], most: int = 3) -> list[tuple[Card, float]]:
    found = get_finder().closest(question, most)
    if notes:
        found += _note_finder(notes).closest(question, most)
    return sorted(found, key=lambda pair: -pair[1])[:most]


def wants_explanation(question: str) -> bool:
    text = question.lower().strip()
    if re.search(r"\bhow (much|many)\b", text) and "should" not in text:
        return False
    return _EXPLAIN.search(text) is not None or (
        _WHAT_IS.match(text) is not None and _A_NUMBER.search(text) is None)


def looks_like_number(question: str) -> bool:
    return _A_NUMBER.search(question.lower()) is not None
