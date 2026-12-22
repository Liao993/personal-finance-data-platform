"""Guess which payment method (card) a statement belongs to."""
from __future__ import annotations

import re


def guess_payment_method(filename: str, text: str, payment_methods: list[str]) -> str | None:
    """The payment method named in the file name, else the one named first in
    the statement text; None when no name appears (the user then picks)."""
    # "_" counts as a space: Card_Red matches "card red statement.pdf".
    for source in (filename, text):
        source = source.replace("_", " ")
        found = []
        for method in payment_methods:
            words = re.escape(method.replace("_", " ").strip()).replace(r"\ ", r"\s+")
            if words and (match := re.search(rf"(?<!\w){words}(?!\w)", source, re.IGNORECASE)):
                found.append((match.start(), -len(method), method))
        if found:
            return min(found)[2]
    return None
