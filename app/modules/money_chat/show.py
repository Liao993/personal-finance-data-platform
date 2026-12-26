"""Draw one chat entry: an answer, an explanation, or a short text."""
from __future__ import annotations

import re

import pandas as pd  # type: ignore
import streamlit as st  # type: ignore
import yaml
from modules.money_chat import look
from modules.money_chat.answer import Answer, format_value
from modules.money_chat.how import how
from modules.money_chat.semantic import SemanticLayerMissing, get_semantic_layer
from modules.money_chat.short_sql import Built, get_builder
from modules.money_chat.understand import Request
from modules.money_chat.worked import Explanation
from utils.card_colors import DETAIL, MAIN

SHORT_TABLE = 15  # longer tables scroll, and can be sorted and downloaded
SIGNS = {"plus": "+", "minus": "−", "equals": "=", "also": ""}


def md(text: str) -> str:
    """Two $ signs would start a formula in Streamlit markdown."""
    return text.replace("$", "\\$")


def show_entry(entry: dict) -> None:
    if entry.get("answer"):
        _show_answer(entry["answer"])
    elif entry.get("card"):
        _show_card(entry["card"])
    else:
        st.markdown(entry.get("text", ""))


# --- an explanation -----------------------------------------------------------

def _show_card(result: Explanation) -> None:
    card = result.card
    st.markdown(f"#### {md(card.title)}")
    st.markdown(md(card.answer))
    if result.table is not None or result.stories:
        when = " vs ".join(p.label for p in result.periods)
        body = ""
        if result.table is not None:
            kinds = result.table.iloc[:, 0]
            shown = result.table.assign(**{"": [SIGNS.get(k, k) for k in kinds]})
            body = look.table(shown, tuple({"equals": "result", "also": "also"}.get(k, "") for k in kinds),
                              signs=True)
        st.html(look.card("With your numbers", " · ".join(p for p in (_first_upper(when), result.names) if p),
                          lines=[" ".join(s.split()) for s in result.stories], body=body))
    source = re.sub(r"MONEY_RULES\.md(?:, (.+))?", lambda m: "your money rules" + (f" (“{m[1]}”)" if m[1] else ""),
                    card.source)
    source = f"[{source}]({card.link})" if card.link else source
    st.caption(f"Source: {md(source)}")
    if card.page:
        st.page_link(card.page, label="Open this page", icon=":material/arrow_forward:")


# --- an answer ----------------------------------------------------------------

def _first_upper(text: str) -> str:
    return text[:1].upper() + text[1:]


def _period_label(text: str) -> str:
    """"2025-03" and "03 Mar" (which sort by themselves) as they are said."""
    if re.fullmatch(r"\d{4}-\d\d", text):
        return f"{pd.Timestamp(text + '-01'):%b %Y}"
    return re.sub(r"^\d\d (?=[A-Z][a-z]{2}$)", "", text)


def ready_table(result: Answer) -> pd.DataFrame:
    """The table with every cell as the text to show."""
    table = result.table.copy()
    first = table.columns[0]
    if first in ("Month", "Year"):
        table[first] = [_period_label(str(v)) for v in table[first]]
    if result.text_table:
        return table
    kind = "percent" if result.percent else "count" if result.count else "money"
    for column in table.columns[1:]:
        # Every column of a comparison is the number itself; else the others are its parts.
        shown = kind if column == table.columns[1] or len(result.values) > 1 else "money"
        table[column] = [format_value(None if pd.isna(v) else v, shown) for v in table[column]]
    return table


def _show_chart(result: Answer) -> None:
    table = result.table.copy()
    first = table.columns[0]
    columns = [label for label, _ in result.values] if len(result.values) > 1 else [table.columns[1]]
    table[first] = [_period_label(str(v)) for v in table[first]]
    if result.percent:
        table[columns] = table[columns].astype(float) * 100
    st.bar_chart(table, x=first, y=columns, x_label="", y_label="%" if result.percent else "", sort=False,
                 color=[MAIN, DETAIL][:len(columns)] if len(columns) < 3 else None, height=240, stack=False)


def _show_answer(result: Answer) -> None:
    table = None if result.table is None or result.table.empty else result.table
    if len(result.values) > 1:
        names = result.about.split(" · ", 1)[1:]  # "2024 vs 2025 · Grocery": the years are on the cards
        st.html(look.grid([
            look.card(result.title, " · ".join([label, *names]), value, detail=i % 2 == 1,
                      under=f"{result.change} against {result.values[0][0]}"
                      if result.change and i == len(result.values) - 1 else "")
            for i, (label, value) in enumerate(result.values)]))
    else:
        st.html(look.card(result.title, _first_upper(result.about), result.values[0][1], lines=result.lines))
    if result.table is not None and table is None:
        st.markdown("Nothing is recorded for this.")
    if table is None:
        return
    if not result.text_table and table.columns[0] in ("Month", "Year") and len(table) > 2:
        _show_chart(result)
    ready = ready_table(result)
    if len(ready) <= SHORT_TABLE:
        st.html(look.card("", body=look.table(ready), detail=True))
    else:
        st.dataframe(ready, hide_index=True, width="stretch", column_config={
            c: st.column_config.TextColumn(alignment="right") for c in ready.columns[1:]
            if look.is_number_column(ready[c])})


# --- how it was worked out ------------------------------------------------------

@st.dialog("How was this worked out?", width="large")
def show_how(entry: dict) -> None:
    result, request = entry.get("answer") or entry.get("card"), entry.get("request")
    sql = result.sql
    try:
        layer = get_semantic_layer()
        metric = layer.metrics.get(getattr(request, "metric", None) or "")
        built = how(request, sql, get_builder(), metric.sum_of if metric else None)
    except (SemanticLayerMissing, OSError, KeyError):
        built = Built([], "")
    if isinstance(result, Answer) and result.meaning:
        # The dbt text can point to a section of MONEY_RULES.md: "(s.1)".
        st.markdown(md(re.sub(r" \((MONEY_RULES\.md )?s\.[\d.]+\)", "", result.meaning)))
    if built.steps:
        st.markdown("##### In short")
        st.markdown("\n".join(f"{i}. {md(step)}" for i, step in enumerate(built.steps, 1)))
    if built.sql:
        st.markdown("##### The query you could write yourself")
        st.code(built.sql, language="sql")
    elif not built.steps and not sql:
        st.markdown("This is a written explanation, shown word for word. No numbers were read for it.")
    if sql and sql != [built.sql]:
        with st.expander("The full query the app ran"):
            st.caption("Written by MetricFlow, the dbt tool that turns a number's definition into SQL. It is longer "
                       "because it also reads the numbers shown beside this one.")
            for one in sql:
                st.code(one, language="sql")
    if isinstance(request, Request):
        with st.expander("Wrong number for your question? Teach the chat"):
            st.markdown("Copy these lines into `app/modules/money_chat/examples.yml`, correct `metric` and "
                        "`show`, and replace real names. The AI reads this list before it picks a number, so "
                        "the next question like this goes right more often.")
            st.code(yaml.safe_dump([{"ask": entry["question"], "metric": request.metric,
                                     "show": request.show}], sort_keys=False, allow_unicode=True,
                                   width=200), language="yaml")
    st.caption((f"Where to check it: {md(result.page)}. " if isinstance(result, Answer) and result.page else "")
               + "The AI never writes the SQL or the amounts. At most it picks which number you mean.")
