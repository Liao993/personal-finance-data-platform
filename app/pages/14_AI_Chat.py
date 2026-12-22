"""AI Chat: ask about your money in plain words.

A model on this computer picks which dbt metric the question is about; the
number comes from the database (modules/money_chat, dbt semantic_layer.yml).
Stock questions use the Investment Portfolio page's own signals (stocks.py).
"""
from __future__ import annotations

import datetime as dt
import os
from zoneinfo import ZoneInfo

import psycopg2  # type: ignore
import streamlit as st  # type: ignore
import yaml
from backend.portfolio_signals import load_signals
from modules.money_chat.answer import NoAnswer, answer
from modules.money_chat.local_model import get_picker
from modules.money_chat.names import read_all_names, read_tickers
from modules.money_chat.semantic import SemanticLayerMissing, get_semantic_layer
from modules.money_chat.stocks import StockRequest, answer_stocks, read_stock_question
from modules.money_chat.understand import Request, understand
from utils.local_model import LocalAIUnavailable
from utils.marts import MISSING_MESSAGE

STARTERS = {
    ":material/shopping_cart: Groceries per month": "How much do groceries cost per month in {last}?",
    ":material/compare_arrows: Spending, two years": "Compare my spending in {before} and {last}",
    ":material/savings: Saving rate by year": "What is my saving rate by year?",
    ":material/account_balance: My funds today": "Show the balance of each fund",
    ":material/trending_up: Buy signals today": "Which stocks and ETFs have a buy signal?",
    ":material/flight: Trips by cost": "What did each trip cost?",
}
NOT_FOUND = ("I can't answer that with the numbers in this app. Open **What can I ask?** for "
             "what I know, or try other words.")


def _today() -> dt.date:
    return dt.datetime.now(ZoneInfo(os.environ.get("APP_TIMEZONE") or "America/Toronto")).date()


def _md(text: str) -> str:
    """Two $ signs would start a formula in Streamlit markdown."""
    return text.replace("$", "\\$")


def _reply(question: str) -> dict:
    """The chat entry for a question: {"text"} or {"answer", "request"}."""
    try:
        before = next((e["request"] for e in reversed(st.session_state["money_chat"])
                       if e.get("request")), None)
        stock = read_stock_question(question, read_tickers(),
                                    before if isinstance(before, StockRequest) else None)
        if stock:
            result = answer_stocks(stock, load_signals()["signals"])
            if isinstance(result, str):
                return {"text": _md(result)}
            return {"answer": result, "request": stock, "question": question}
        layer = get_semantic_layer()
        request = understand(
            question, layer.metrics, read_all_names(),
            lambda text, choices: get_picker().pick(text, choices), _today(),
            before if isinstance(before, Request) else None)
        if request is None:
            return {"text": NOT_FOUND}
        return {"answer": answer(request, layer), "request": request, "question": question}
    except LocalAIUnavailable:
        return {"text": "The chat's AI model is not installed on this computer yet. Run "
                        "`./prod.sh get-ai-model` once (on dev: `./dev.sh get-ai-model`)."}
    except SemanticLayerMissing:
        return {"text": MISSING_MESSAGE}
    except (NoAnswer, RuntimeError, ValueError, psycopg2.Error) as error:
        return {"text": f"I couldn't work that out: {error}"}


def _show_table(result) -> None:
    if result.text_table:
        st.dataframe(result.table, hide_index=True, width="stretch")
        return
    kind = "percent" if result.percent else "%d" if result.count else "$%,.2f"
    st.dataframe(
        result.table, hide_index=True, width="stretch",
        column_config={
            column: st.column_config.NumberColumn(
                format=kind if i == 0 else "$%,.2f")
            for i, column in enumerate(result.table.columns[1:])
        })


def _show_answer(entry: dict) -> None:
    result, request = entry["answer"], entry["request"]
    with st.container(border=True):
        st.markdown(f"**{result.title}** · {_md(result.about)}")
        if len(result.values) > 1:
            columns = st.columns(len(result.values))
            for i, (column, (label, value)) in enumerate(zip(columns, result.values)):
                last = i == len(result.values) - 1
                column.metric(label, value, delta=result.change if last else None,
                              delta_color="off")
        else:
            st.markdown(f"## {_md(result.values[0][1])}")
        if result.lines:
            st.markdown("\n".join(f"- {_md(line)}" for line in result.lines))
        if result.table is not None:
            if result.table.empty:
                st.markdown("Nothing recorded for this.")
            else:
                _show_table(result)
        if result.page:
            st.caption(f":material/fact_check: Compare with: {result.page}")
        with st.expander("How was this worked out?"):
            if result.meaning:
                st.markdown(_md(result.meaning))
            for sql in result.sql:
                st.code(sql, language="sql")
            if isinstance(request, Request):
                st.markdown("Wrong number for your question? Copy these lines into "
                            "`examples.yml`, correct them, and the chat learns this wording "
                            "(replace real names first).")
                st.code(yaml.safe_dump([{"ask": entry["question"], "metric": request.metric,
                                         "show": request.show}], sort_keys=False,
                                       allow_unicode=True, width=200), language="yaml")


def _what_can_i_ask() -> None:
    try:
        metrics = get_semantic_layer().metrics.values()
    except (SemanticLayerMissing, RuntimeError, ValueError):
        return
    groups: dict[str, list[str]] = {}
    for metric in metrics:
        if metric.ask:
            groups.setdefault(metric.group, []).append(metric.label)
    order = ("Spending", "Money in", "Saving", "Funds", "Travel")
    with st.expander("What can I ask?"):
        st.markdown("\n\n".join(f"**{group}**: " + " · ".join(sorted(groups[group]))
                                for group in order if group in groups)
                    + "\n\n**Stocks and ETFs**: EPS · P/E · Buy signal (your holdings and "
                      "watch list)")
        st.markdown(
            "Add a **time** (2025, March 2025, last year, since 2024, 2024 vs 2025), a **name** "
            "(a category, fund, income source or trip), or **how to show it** (by month, by "
            "category, each fund, average per month). No time means all years. Then follow up "
            "with *\"and in 2024?\"*.")


def _starters() -> str | None:
    year = _today().year - 1
    columns = st.columns(3)
    for i, (label, question) in enumerate(STARTERS.items()):
        if columns[i % 3].button(label, width="stretch", key=f"money_chat_start_{i}"):
            return question.format(last=year, before=year - 1)
    return None


def chat_page() -> None:
    st.set_page_config(page_title="AI Chat", page_icon="💬", layout="centered")
    history = st.session_state.setdefault("money_chat", [])
    left, right = st.columns([4, 1], vertical_alignment="bottom")
    left.title("Ask about your money")
    if history and right.button("New chat", icon=":material/refresh:", width="stretch"):
        history.clear()
        st.rerun()
    st.caption("Runs on this computer: your questions and numbers are not sent anywhere. The "
               "AI only picks which number you mean; the amount comes from the same data as "
               "your dashboards.")
    clicked = None
    if not history:
        clicked = _starters()
    _what_can_i_ask()

    for entry in history:
        with st.chat_message(entry["role"]):
            if entry.get("answer"):
                _show_answer(entry)
            else:
                st.markdown(entry["text"])

    question = st.chat_input("For example: how much did I spend on groceries in 2025?") or clicked
    if not question:
        return
    with st.chat_message("user"):
        st.markdown(_md(question))
    with st.chat_message("assistant"), st.spinner("Looking it up (the first question takes "
                                                  "longer: the AI is starting)..."):
        entry = _reply(question)
    history += [{"role": "user", "text": _md(question)}, {"role": "assistant", **entry}]
    st.rerun()


chat_page()
