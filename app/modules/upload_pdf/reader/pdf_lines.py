"""PDF -> text lines that still know where each character sits on the page.

The position is what lets parse.py find the amount column by itself, whatever
the bank calls it and wherever it moves it. Runs in this process: no network.
"""
from __future__ import annotations

from dataclasses import dataclass, field

LINE_TOLERANCE = 3  # points: words this close vertically are on one line


class UnreadablePdf(ValueError):
    """The file has no text to read. The message is shown to the user."""


@dataclass
class Line:
    page: int
    text: str
    # One (x0, x1) per character of `text`.
    spans: list[tuple[float, float]] = field(repr=False, default_factory=list)
    number: int = 0  # position in the document, set by parse_statement

    def x0(self, start: int) -> float:
        return self.spans[start][0]

    def x1(self, end: int) -> float:
        return self.spans[end - 1][1]


def line_from_words(page: int, words: list[dict]) -> Line:
    """Join words (dicts with text, x0, x1) left to right with single spaces."""
    text, spans = "", []
    for word in sorted(words, key=lambda w: w["x0"]):
        if text:
            text += " "
            spans.append((spans[-1][1], word["x0"]))
        width = (word["x1"] - word["x0"]) / max(len(word["text"]), 1)
        for position, char in enumerate(word["text"]):
            left = word["x0"] + position * width
            text += char
            spans.append((left, left + width))
    return Line(page, text, spans)


def _group_into_lines(page: int, words: list[dict]) -> list[Line]:
    lines, current, top = [], [], None
    for word in sorted(words, key=lambda w: (w["top"], w["x0"])):
        if top is not None and word["top"] - top > LINE_TOLERANCE:
            lines.append(line_from_words(page, current))
            current = []
        if not current:
            top = word["top"]
        current.append(word)
    if current:
        lines.append(line_from_words(page, current))
    return lines


def read_lines(pdf_file) -> list[Line]:
    import pdfplumber
    from pdfplumber.utils.exceptions import PdfminerException

    pdf_file.seek(0)
    lines: list[Line] = []
    try:
        with pdfplumber.open(pdf_file) as pdf:
            for number, page in enumerate(pdf.pages, start=1):
                lines += _group_into_lines(number, page.extract_words())
    except PdfminerException as error:
        raise UnreadablePdf(
            "The PDF could not be opened. If it asks for a password, save a copy "
            "without one (Print > Save as PDF) and upload that."
        ) from error
    if not lines:
        raise UnreadablePdf(
            "This PDF is a scan (a picture), so there is no text to read. "
            "Download the original statement from the bank's website instead."
        )
    return lines
