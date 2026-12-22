"""Pick the metric for a question with a small model that runs on this computer.

Downloaded once (./prod.sh get-ai-model) and loaded in offline mode. It can't write a number or SQL: it may only choose one line of a
closed list, "metric | show", and every other word is blocked while it answers.
"""
from __future__ import annotations

import copy
import os
import threading
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml
from modules.money_chat.semantic import Metric, get_semantic_layer, manifest_path
from utils import local_model

MODEL_DIR = Path(os.environ.get("CHAT_AI_MODEL_DIR", "/models/question-reader"))
NONE = "none"
TOTAL, AVERAGE = "total", "average"
HERE = Path(__file__).parent
_lock = threading.Lock()  # one question at a time: they share the read prompt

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


def prompt_messages(metrics: dict[str, Metric]) -> list[dict]:
    lines = "\n".join(f"- {m.name}: {m.ask}" for m in metrics.values() if m.ask)
    messages = [{"role": "system", "content": SYSTEM_PROMPT.format(metrics=lines)}]
    for ask, choice in load_examples():
        messages += [{"role": "user", "content": ask},
                     {"role": "assistant", "content": _line(choice)}]
    return messages


class MetricPicker:
    """Reads the prompt once and keeps it, so a question takes a second or two
    instead of reading every metric and example again."""

    def __init__(self, metrics: dict[str, Metric],
                 load=lambda: local_model.load(MODEL_DIR)):
        self._load = load
        tokenizer, model = load()  # first: it explains a missing model or library
        import torch
        self._torch = torch
        self._metrics = {name: m for name, m in metrics.items() if m.ask}
        self._tokenizer = tokenizer
        self._messages = prompt_messages(self._metrics)
        marker = "@@question@@"
        text = self._chat(marker)
        before, self._after = text.split(marker)
        self._before = self._tokens(before)
        with torch.inference_mode():
            self._read = model(input_ids=torch.tensor([self._before]), use_cache=True,
                                     logits_to_keep=1).past_key_values

    def _chat(self, question: str) -> str:
        return self._tokenizer.apply_chat_template(
            [*self._messages, {"role": "user", "content": question}],
            tokenize=False, add_generation_prompt=True, enable_thinking=False)

    def _tokens(self, text: str) -> list[int]:
        return self._tokenizer(text, add_special_tokens=False)["input_ids"]

    def pick(self, question: str, choices: list[Choice]) -> Choice:
        """The most likely of the choices, read one token at a time."""
        torch = self._torch
        end = self._tokenizer.eos_token_id
        left = {tuple(self._tokens(_line(c)) + [end]): c for c in choices}
        _, model = self._load()  # may have been let go for the statement reader
        with _lock, torch.inference_mode():
            cache = copy.deepcopy(self._read)
            feed = self._tokens(question.strip()[:300] + self._after)
            for place in range(max(map(len, left))):
                step = model(input_ids=torch.tensor([feed]), past_key_values=cache,
                             use_cache=True, logits_to_keep=1)
                cache = step.past_key_values
                options = sorted({tokens[place] for tokens in left})
                best = options[int(step.logits[0, -1, options].argmax())]
                left = {t: c for t, c in left.items() if t[place] == best}
                if len(left) == 1:
                    break
                feed = [best]
        return next(iter(left.values()))


@lru_cache(maxsize=1)
def _picker(modified: float) -> MetricPicker:
    return MetricPicker(get_semantic_layer().metrics)


def get_picker() -> MetricPicker:
    """Loaded once; again after dbt or the examples changed."""
    return _picker(max(manifest_path().stat().st_mtime,
                       (HERE / "examples.yml").stat().st_mtime))
