"""What you can ask, by topic: the cards of an empty conversation (the first four)
and of "What can I ask?". A new one: ask it once on dev."""
from __future__ import annotations

import streamlit as st  # type: ignore
from modules.money_chat.reply import today
from modules.money_chat.show import md

# title, icon, what it covers, questions. {last} and {before} = the last two full years.
TOPICS = (
    ("Spending", "shopping_cart", "Where your money goes", (
        "How much do groceries cost per month in {last}?",
        "Compare my spending in {before} and {last}",
        "What was my biggest expense in {last}?")),
    ("Saving", "savings", "What you keep, and where it is", (
        "What is my saving rate by year?",
        "Show the balance of each fund",
        "How much did I put into retirement in {last}?")),
    ("Investments", "trending_up", "Your holdings, targets and buy signals", (
        "Am I on target?",
        "Where should 1000 dollars of new money go?",
        "Which stocks and ETFs have a buy signal?")),
    ("How it works", "menu_book", "The rules behind your numbers", (
        "How is my cash flow calculated in {last}?",
        "How is my TFSA amount recorded?",
        "How do I record a refund?")),
    ("Looking ahead", "event_upcoming", "Estimates from your own past months", (
        "What will next year look like?",
        "How much will I spend on groceries next year?",
        "What went up most?")),
    ("Single records", "receipt_long", "One expense, income or transaction, with its ID", (
        "What are my 5 biggest expenses in {last}?",
        "When was my last deposit?",
        "Find expenses over 500 dollars in {last}")),
    ("Portfolio", "pie_chart", "Value, gain and P/E", (
        "What is my portfolio worth?",
        "What are my biggest holdings?",
        "What is the P/E of my stocks?")),
    ("Canada today", "account_balance", "Public figures of the Bank of Canada", (
        "What is the interest rate?",
        "What is inflation now?",
        "What is the US dollar rate?")),
)


def questions(topic) -> list[str]:
    year = today().year - 1
    return [question.format(last=year, before=year - 1) for question in topic[3]]


def topic_cards(topics, place: str, per_row: int = 2) -> str | None:
    """Cards of questions, the first row orange and the next blue. Returns the question clicked."""
    clicked = None
    for row in range(0, len(topics), per_row):
        color = "detail" if row // per_row % 2 else "main"
        for column, topic in zip(st.columns(per_row), topics[row:row + per_row]):
            title, icon, about, _ = topic
            with column.container(key=f"chat_{color}_{place}_{icon}", height="stretch", gap="xsmall"):
                st.markdown(f"**:material/{icon}: {title}**  \n:gray[{about}]")
                for question in questions(topic):
                    if st.button(md(question), key=f"chat_{place}_{question}", type="tertiary"):
                        clicked = question
    return clicked
