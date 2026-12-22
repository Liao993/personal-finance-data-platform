"""Second reader: a small language model that runs inside this app.

Used only for lines the rules in parse.py could not place, so most statements
never start it. Privacy: the model is a folder of files on this computer
(downloaded once, see RUNBOOK.md), loaded with the Transformers library in
offline mode. Nothing on the statement is sent anywhere.

The model may only copy. Every row it returns is checked against the text it
was given (read_reply): an amount that is not printed, or a shop that is not
printed next to that amount, is thrown away.
"""
from __future__ import annotations

import os
import re
from collections import Counter
from pathlib import Path

from modules.upload_pdf.reader.parse import ParsedStatement, Transaction
from modules.upload_pdf.reader.pdf_lines import Line
from modules.upload_pdf.reader.values import find_dates, find_money
from utils import local_model
from utils.local_model import LocalAIUnavailable  # noqa: F401 (pages catch it)

MODEL_DIR = Path(os.environ.get("STATEMENT_AI_MODEL_DIR", "/models/statement-reader"))
BLOCKS_PER_PROMPT = 8  # short prompts: a small model starts mixing up long ones
MAX_BLOCKS = 80        # keeps the slowest case to a few minutes
BLOCK_LINES = 4        # a transaction is spread over this many lines at most

SYSTEM_PROMPT = """You read lines copied from a credit card statement and list the transactions in them.
Write one transaction per line as: date | description | amount
Rules:
- Copy the date, description and amount exactly as printed. Never invent or calculate anything.
- Each block of lines holds at most one transaction. If no date is printed for it, write ? as the date.
- Keep the minus sign or CR of a refund or payment.
- Skip balances, totals, credit limits, interest rates, headers and advertising.
- If there is no transaction, write NONE."""
EXAMPLE_INPUT = """Your new balance $812.40

Mar 3
CORNER BAKERY TORONTO ON
Card ending 1234 $18.25

Mar 5 CITY PARKING 7.00 CR"""
EXAMPLE_REPLY = "Mar 3 | CORNER BAKERY TORONTO ON | 18.25\nMar 5 | CITY PARKING | 7.00 CR"


def is_installed() -> bool:
    return local_model.is_installed(MODEL_DIR)


def ask_model(text: str) -> str:
    tokenizer, model = local_model.load(MODEL_DIR)  # first: it explains a missing model or library
    import torch

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": EXAMPLE_INPUT},
        {"role": "assistant", "content": EXAMPLE_REPLY},
        {"role": "user", "content": text},
    ]
    inputs = tokenizer.apply_chat_template(
        messages, add_generation_prompt=True, return_tensors="pt", return_dict=True,
        enable_thinking=False,  # ignored by models without a thinking mode
    )
    with torch.inference_mode():
        output = model.generate(**inputs, max_new_tokens=45 * BLOCKS_PER_PROMPT, do_sample=False)
    return tokenizer.decode(output[0][inputs["input_ids"].shape[1]:], skip_special_tokens=True)


def blocks_to_ask(parsed: ParsedStatement) -> list[list[Line]]:
    """One block of lines per unclear amount: the amount's line and the lines
    above it, up to the previous amount."""
    unused = {line.number: line for line in parsed.unused}
    blocks = []
    for line in parsed.unclear[:MAX_BLOCKS]:
        block = [line]
        for distance in range(1, BLOCK_LINES):
            near = unused.get(line.number - distance)
            if near is None or near.page != line.page or find_money(near.text):
                break
            block.append(near)
        blocks.append(block[::-1])
    return blocks


def _words(text: str) -> Counter:
    return Counter(re.findall(r"[^\W_]+", text.lower()))


def _row_from_block(date_text: str, items: str, amount, block: list[Line],
                    parsed: ParsedStatement) -> Transaction | None:
    """The row, if this block really prints it. The amount's sign and the date
    are taken from the statement, never from the model."""
    if _words(items) - _words(" ".join(line.text for line in block)):
        return None
    for line in block:
        printed = next((m for m in find_money(line.text) if abs(m.amount) == amount), None)
        if printed:
            break
    else:
        return None
    dates = {date.resolve(parsed.day_first, parsed.statement_end)
             for each in block for date in find_dates(each.text)}
    said = find_dates(date_text)
    date = said[0].resolve(parsed.day_first, parsed.statement_end) if said else None
    if date not in dates:
        date = dates.pop() if len(dates) == 1 else None
    loose = parsed.dash_separators and printed.loose_dash
    return Transaction(date, items, abs(printed.amount) if loose else printed.amount,
                       line.page, line.number, read_by="local AI")


def read_reply(reply: str, blocks: list[list[Line]], parsed: ParsedStatement) -> list[Transaction]:
    """Keep only rows printed in one of `blocks`; each block gives one row."""
    left, rows = list(blocks), []
    for reply_line in reply.splitlines():
        parts = [part.strip() for part in reply_line.split("|")]
        if len(parts) != 3 or not re.search(r"[^\W\d_]", parts[1]):
            continue
        items = re.sub(r"[\s\-–|]*\$?[\d,]+\.\d{2}$", "", parts[1])  # amount copied along
        money = find_money(parts[2])
        if len(money) != 1 or not items:
            continue
        for block in left:
            row = _row_from_block(parts[0], items, abs(money[0].amount), block, parsed)
            if row:
                rows.append(row)
                left.remove(block)
                break
    return rows


def read_with_ai(parsed: ParsedStatement, ask=ask_model) -> list[Transaction]:
    blocks = blocks_to_ask(parsed)
    rows: list[Transaction] = []
    for start in range(0, len(blocks), BLOCKS_PER_PROMPT):
        chunk = blocks[start:start + BLOCKS_PER_PROMPT]
        text = "\n\n".join("\n".join(line.text for line in block) for block in chunk)
        rows += read_reply(ask(text), chunk, parsed)
    return rows
