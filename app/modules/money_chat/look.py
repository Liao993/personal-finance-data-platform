"""How AI Chat looks: the same cards as House Expenses (a neutral box with a
thin orange or blue strip on top), as HTML for answers and CSS for the rest."""
from __future__ import annotations

import re
from html import escape

import pandas as pd  # type: ignore
from utils.card_colors import DETAIL, MAIN

BOX = "border: 1px solid rgba(128,128,128,.28); border-radius: 10px; background: rgba(128,128,128,.08);"

# Streamlit puts st-key-<key> on a container, so these rules reach only this page's parts.
CSS = f"""<style>
/* one accent colour for buttons, instead of the theme's red */
button[kind^="primary"] {{background: {MAIN}; border-color: {MAIN}; color: #1c1206;}}
button[kind^="primary"]:hover {{background: {MAIN}; border-color: {MAIN}; color: #1c1206; filter: brightness(1.08);}}
button[kind^="primary"]:disabled {{opacity: .4; filter: none;}}
button[kind="secondary"]:hover {{border-color: {MAIN}; color: {MAIN};}}
button[kind="tertiary"]:hover {{color: {MAIN};}}
[role="tab"][aria-selected="true"], [role="tab"][aria-selected="true"] *, [role="tab"]:hover * {{color: {MAIN} !important;}}
[data-baseweb="tab-highlight"], [role="tab"] [class*="indicator" i], .react-aria-SelectionIndicator {{background-color: {MAIN} !important;}}

/* cards */
.chat-grid {{display: grid; gap: 14px; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));}}
.chat-card {{padding: 16px 18px; {BOX} border-top: 4px solid {MAIN}; overflow-x: auto; line-height: 1.45;}}
.chat-card.detail {{border-top-color: {DETAIL};}}
.chat-card .title {{font-size: 1.1rem; font-weight: 600; line-height: 1.3;}}
.chat-card .muted {{opacity: .72;}}
.chat-card .value {{font-size: 1.9rem; font-weight: 700; line-height: 1.3; margin-top: 4px;}}
.chat-card .line {{display: flex; justify-content: space-between; flex-wrap: wrap; gap: 0 14px; margin-top: 8px;}}
.chat-card .line span:last-child {{font-weight: 600; font-variant-numeric: tabular-nums;}}
.chat-card .note {{opacity: .8; margin-top: 8px;}}
.chat-card table {{width: 100%; border-collapse: collapse; margin: 8px 0 0; font-variant-numeric: tabular-nums;}}
.chat-card th, .chat-card td {{border: 0; border-bottom: 1px solid rgba(128,128,128,.22); padding: 8px 10px 8px 0;
  text-align: left; vertical-align: top;}}
.chat-card tr:last-child td {{border-bottom: 0;}}
.chat-card th {{font-weight: 600; opacity: .72;}}
.chat-card th.number, .chat-card td.number {{text-align: right; padding: 8px 0 8px 10px; white-space: nowrap;}}
.chat-card tr.result td {{font-weight: 700; border-top: 2px solid rgba(128,128,128,.5);}}
.chat-card tr.also td {{opacity: .72;}}
.chat-card td.sign {{width: 1.6rem; opacity: .72;}}
.chat-words {{display: flex; flex-wrap: wrap; gap: 6px 8px; margin: 4px 0 12px;}}
.chat-words span {{padding: 2px 10px; border: 1px solid rgba(128,128,128,.35); border-radius: 999px; font-size: .92rem;}}

/* a group of questions: the same card, with buttons in it */
[class*="st-key-chat_main_"], [class*="st-key-chat_detail_"] {{padding: 14px 18px 12px; {BOX} border-top: 4px solid {MAIN};}}
[class*="st-key-chat_detail_"] {{border-top-color: {DETAIL};}}
[class*="st-key-chat_main_"] button, [class*="st-key-chat_detail_"] button {{min-height: 0; padding: 5px 0;}}
[class*="st-key-chat_main_"] button *, [class*="st-key-chat_detail_"] button * {{justify-content: flex-start; text-align: left;}}

/* the conversation: your question on the right, the answer below it */
[class*="st-key-chat_said_"] {{width: fit-content; max-width: 80%; margin-left: auto; padding: 8px 16px;
  border-radius: 16px 16px 4px 16px; background: rgba(128,128,128,.22);}}

/* one screen: the chat box scrolls inside, the input is always right below it */
[data-testid="stMainBlockContainer"] {{padding-top: 3.2rem; padding-bottom: 1rem;}}
:has(> .st-key-chat_box) {{height: calc(100dvh - 18rem) !important; flex-basis: calc(100dvh - 18rem) !important; min-height: 320px;}}
.st-key-chat_box {{height: 100% !important; border-radius: 10px;}}
.st-key-chat_input [data-testid="stChatInput"] > div {{border: 2px solid {MAIN}; border-radius: 10px;}}
.st-key-chat_panel {{padding: 14px; {BOX} max-height: calc(100dvh - 12.5rem); overflow-y: auto; flex-wrap: nowrap;}}
.st-key-chat_panel button {{min-width: 0; max-width: 100%; min-height: 2.1rem; padding: 4px 10px;}}
.st-key-chat_panel button * {{min-width: 0; max-width: 100%;}}
.st-key-chat_panel button:not([kind="primary"]) * {{justify-content: flex-start; text-align: left;}}
.st-key-chat_panel button p {{overflow: hidden; text-overflow: ellipsis; white-space: nowrap;}}
.st-key-chat_panel .heading {{font-weight: 600; margin-top: 10px;}}
.st-key-chat_panel .heading span {{font-weight: 400; opacity: .72; float: right;}}
.st-key-chat_open button {{background: rgba(128,128,128,.18); border-left: 3px solid {MAIN}; border-radius: 4px 8px 8px 4px;}}
</style>"""


def _bold(text: str) -> str:
    """Safe HTML of a text; **bold** and *emphasis* are the only marks kept."""
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", escape(text))
    return re.sub(r"(?<![\w*])\*([^*\n]+)\*(?![\w*])", r"<i>\1</i>", text)


def _line(text: str) -> str:
    """"Date: 2025-02-26" becomes a row with the value on the right; a sentence stays one."""
    label, colon, value = text.partition(": ")
    if colon and len(label) <= 48 and len(value) <= 42 and not value.endswith("."):
        return f"<div class='line'><span>{_bold(label)}</span><span>{_bold(value)}</span></div>"
    return f"<div class='note'>{_bold(text if text.endswith(('.', '?', '!', '”')) else text + '.')}</div>"


def card(title: str, about: str = "", value: str = "", under: str = "", lines=(), body: str = "",
         detail: bool = False) -> str:
    """One card: title, what it is about, the amount, a text under it, lines, and more HTML."""
    parts = [f"<div class='title'>{_bold(title)}</div>" if title else "",
             f"<div class='muted'>{_bold(about)}</div>" if about else "",
             f"<div class='value'>{escape(value)}</div>" if value else "",
             f"<div class='muted'>{_bold(under)}</div>" if under else "",
             *(_line(line) for line in lines), body]
    return f"<div class='chat-card{' detail' if detail else ''}'>{''.join(parts)}</div>"


def grid(cards: list[str]) -> str:
    return f"<div class='chat-grid'>{''.join(cards)}</div>"


_NUMBER = re.compile(r"^(no data|on target|not known|[-+]?(US)?\$?[-+]?[\d,]+(\.\d+)?( ?%| points)?|(Buy|Sell) \$[\d,.]+)?$")


def is_number_column(values) -> bool:
    return any(str(v) for v in values) and all(_NUMBER.match(str(v)) for v in values)


def table(df: pd.DataFrame, rows: tuple[str, ...] = (), signs: bool = False) -> str:
    """A table of ready texts; columns of amounts go to the right. ``rows`` = a class per
    row, ``signs`` = the first column is + - =."""
    kinds = ["sign" if signs and i == 0 else "number" if i and is_number_column(df.iloc[:, i]) else ""
             for i in range(df.shape[1])]
    head = "".join(f"<th class='{k}'>{escape(str(c))}</th>" for k, c in zip(kinds, df.columns))
    body = "".join(
        f"<tr class='{rows[n] if rows else ''}'>"
        + "".join(f"<td class='{k}'>{escape(str(v))}</td>" for k, v in zip(kinds, row)) + "</tr>"
        for n, row in enumerate(df.itertuples(index=False)))
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def words(items) -> str:
    return "<div class='chat-words'>" + "".join(f"<span>{escape(i)}</span>" for i in items) + "</div>"
