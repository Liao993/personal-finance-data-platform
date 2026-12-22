"""Score AI Chat on test_questions.yml: does it pick the right number?

Run by `./dev.sh chat-score` after a change to the examples, the metrics' `ask`
words or the model. It uses invented names, needs no database, and never
prints a real one.
"""
from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

import yaml
from modules.money_chat.local_model import NONE, TOTAL, get_picker
from modules.money_chat.question import Names
from modules.money_chat.semantic import get_semantic_layer
from modules.money_chat.understand import understand
from utils.funds import DEFAULT_NAMES

QUESTIONS = Path(__file__).resolve().parents[1] / "modules" / "money_chat" / "test_questions.yml"
TODAY = dt.date(2026, 12, 22)
NAMES = Names(
    categories={"Grocery": "grocery", "Food Outside": "food_outside", "Gas": "gas", "Car": "car",
                "Gifts": "gifts", "Donation": "donation", "Clothing": None, "Technology": None,
                "Others": None},
    funds={DEFAULT_NAMES["travel"]: "short_term", DEFAULT_NAMES["retirement"]: "long_term",
           DEFAULT_NAMES["medium_term"]: "medium_term", DEFAULT_NAMES["emergency"]: "emergency",
           DEFAULT_NAMES["house"]: "house", "Family Support": "family", "Loans out": "loans"},
    sources=("Salary", "Tax refund", "Dividend"), payers=("Company A",),
    trips=("Vancouver-072024", "Montreal-122025", "Ottawa-042024"),
    travel_categories=("Hotel", "Food"), accounts=("Main Chequing",),
)


def main() -> int:
    metrics, pick = get_semantic_layer().metrics, get_picker().pick
    for group in yaml.safe_load(QUESTIONS.read_text()):
        right = 0
        for item in group["questions"]:
            got = understand(item["ask"], metrics, NAMES, pick, TODAY)
            wanted = (item["metric"], item.get("show", TOTAL))
            chosen = (got.metric, got.show) if got else (NONE, TOTAL)
            right += chosen == wanted
            if chosen != wanted:
                print(f"  WRONG  {item['ask']}\n         wanted {' | '.join(wanted)}, "
                      f"got {' | '.join(chosen)}")
        print(f"{group['set']}: {right} of {len(group['questions'])} right")
    return 0


if __name__ == "__main__":
    sys.exit(main())
