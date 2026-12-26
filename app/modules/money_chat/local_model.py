"""Pick the metric for a question with a small model that runs on this computer.

Downloaded once (./prod.sh get-ai-model) and run offline. It can't write a
number or SQL: it may only choose one line of a closed list, "metric | show",
and every other word is blocked while it answers.
"""
from __future__ import annotations

import hashlib
import os
import tempfile
import threading
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml
from modules.money_chat.semantic import (
    Metric,
    SemanticLayerMissing,
    get_semantic_layer,
    manifest_path,
)
from utils import local_model
from utils.local_model import message

MODEL_DIR = Path(os.environ.get("CHAT_AI_MODEL_DIR", "/models/question-reader"))
NONE = "none"
TOTAL, AVERAGE = "total", "average"
HERE = Path(__file__).parent
CONTEXT = 3072            # tokens: the prompt is about 1,700
MOST_QUESTION = 600       # tokens of a question that are read
NO_THINKING = "<think>\n\n</think>\n\n"  # the model answers at once, without reasoning first

SYSTEM_PROMPT = """You choose which number of a personal finance app answers a question.
Reply with one line: metric | show

metric is one of these:
{metrics}
- none: anything else, for example advice, weather, news, or changing data

show is one of these:
- total: one number
- average: an average per month
- month, year, category, fund, source, payer, trip, travel_category, account_name: a list with one line for each"""


@dataclass(frozen=True)
class Choice:
    metric: str
    show: str


def load_examples(path: Path = HERE / "examples.yml") -> list[tuple[str, Choice]]:
    return [(item["ask"], Choice(item["metric"], item.get("show", TOTAL)))
            for item in yaml.safe_load(path.read_text())]


def shows(metric: Metric) -> list[str]:
    """How a metric can be shown: only what the semantic layer allows."""
    options = [TOTAL]
    if metric.has_period and metric.format == "money":
        options.append(AVERAGE)
    return options + metric.ask_by


def _line(choice: Choice) -> str:
    return choice.metric if choice.metric == NONE else f"{choice.metric} | {choice.show}"


def prompt_text(metrics: dict[str, Metric]) -> str:
    """The instructions and examples: the same for every question."""
    lines = "\n".join(f"- {m.name}: {m.ask}" for m in metrics.values() if m.ask)
    return message("system", SYSTEM_PROMPT.format(metrics=lines)) + "".join(
        message("user", ask) + message("assistant", _line(choice))
        for ask, choice in load_examples())


class MetricPicker:
    """The model reads the prompt once and keeps it, so a question takes about a
    second instead of reading every metric and example again."""

    def __init__(self, metrics: dict[str, Metric]):
        self._prompt = prompt_text(metrics) + f"{local_model.START}user\n"

    def _read_prompt(self, model: local_model.LocalModel) -> int:
        """The number of tokens the model holds before a question."""
        tokens = model.tokens(self._prompt)
        model.read_prompt(tokens, _prompt_file(tokens))
        return len(tokens)

    def start(self) -> None:
        """Load the model and let it read the prompt, before there is a question."""
        with local_model.use(MODEL_DIR, CONTEXT) as model:
            self._read_prompt(model)

    def pick(self, question: str, choices: list[Choice]) -> Choice:
        """The most likely of the choices, read one token at a time."""
        with local_model.use(MODEL_DIR, CONTEXT) as model:
            read, place = self._read_prompt(model), 0
            end = model.tokens(local_model.END)
            left = {tuple(model.tokens(_line(c)) + end): c for c in choices}
            feed = model.tokens(question.strip()[:300], marks=False)[:MOST_QUESTION]
            feed += model.tokens(
                f"{local_model.END}\n{local_model.START}assistant\n{NO_THINKING}")
            while len(left) > 1:
                options = sorted({tokens[place] for tokens in left})
                if len(options) == 1:  # no choice here: no need to ask the model
                    best = options[0]
                else:
                    model.read(feed, after=read)
                    read, feed = read + len(feed), []
                    best = model.best(options)
                left = {t: c for t, c in left.items() if t[place] == best}
                feed.append(best)
                place += 1
        return next(iter(left.values()))


def _prompt_file(tokens: list[int]) -> Path:
    """Where the read prompt is kept until the app is deployed again. It holds the
    instructions above and nothing from the database or a question."""
    file = local_model.model_file(MODEL_DIR)
    key = hashlib.sha256(f"{file} {file and file.stat().st_size} {tokens}".encode())
    return Path(tempfile.gettempdir()) / f"chat-prompt-{key.hexdigest()[:16]}"


@lru_cache(maxsize=1)
def _picker(modified: float) -> MetricPicker:
    return MetricPicker(get_semantic_layer().metrics)


def get_picker() -> MetricPicker:
    """Built once; again after dbt or the examples changed."""
    return _picker(max(manifest_path().stat().st_mtime, (HERE / "examples.yml").stat().st_mtime))


def warm_up() -> None:
    """Start the model in the background, so it's ready when a question comes.
    A question asked before that waits for it."""
    threading.Thread(target=_warm_up, daemon=True, name="chat-model").start()


def _warm_up() -> None:
    try:
        from modules.money_chat.knowledge import (
            get_finder,  # reads the semantic layer too
        )
        get_picker().start()
        get_finder()
    except (local_model.LocalAIUnavailable, SemanticLayerMissing, OSError):
        pass  # the page explains it when a question is asked
