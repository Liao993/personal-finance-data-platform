"""The pop-outs of AI Chat: what to ask, and your questions, notes and ratings."""
from __future__ import annotations

import pandas as pd  # type: ignore
import streamlit as st  # type: ignore
from backend import chat_backend as store
from backend.chat_backend import ChatStoreError
from modules.money_chat import look
from modules.money_chat.semantic import SemanticLayerMissing, get_semantic_layer
from modules.money_chat.show import md
from modules.money_chat.topics import TOPICS, topic_cards

ASK = "money_chat_ask"          # a question from a button, asked on the next run
GROUPS = ("Spending", "Money in", "Saving", "Funds", "Travel")

# Why each part exists: (what it is for, what it does for the AI). Keep these exact:
# nothing here retrains the model.
PURPOSE = {
    "questions": (
        "Save a question you ask often. It becomes a button beside the chat, so one click asks it again "
        "with today's numbers.",
        "Nothing: it only saves you typing. It does not teach the AI."),
    "notes": (
        "Write down what the app can't know: your own rule, plan or investment idea. Ask about it later and "
        "the chat shows your text word for word.",
        "The chat knows more right away. A small AI model compares your question with the title of each note "
        "and picks the closest one. It never rewrites your text."),
    "ratings": (
        "Use the thumbs under an answer to say if it was right. The wrong ones are listed here.",
        "Nothing by itself: the AI does not learn from a thumb. The list shows what to fix. Add a "
        "correct example for a wrong question, and the AI reads it from then on."),
}


def _purpose(part: str) -> None:
    what, effect = PURPOSE[part]
    st.html(look.grid([look.card("What it is for", lines=[what]),
                       look.card("What it does for the AI", lines=[effect], detail=True)]))


@st.dialog("My questions, notes and ratings", width="large")
def show_setup() -> None:
    questions, notes, ratings = st.tabs(["My questions", "My notes", "Ratings"])
    try:
        with questions:
            _purpose("questions")
            _edit_questions()
        with notes:
            _purpose("notes")
            _edit_notes()
        with ratings:
            _purpose("ratings")
            _ratings()
    except ChatStoreError as error:
        st.error(str(error))


def _edit_questions() -> None:
    for question_id, question in store.quick_questions():
        text, remove = st.columns([8, 1], vertical_alignment="center")
        text.markdown(md(question))
        if remove.button("", key=f"chat_quick_delete_{question_id}", icon=":material/delete:",
                         type="tertiary", help="Remove this button"):
            store.delete_quick_question(question_id)
            st.rerun(scope="fragment")
    with st.form("chat_quick_add", clear_on_submit=True, border=False):
        question = st.text_input("New question", max_chars=200,
                                 placeholder="How much did I spend on groceries this month?")
        if st.form_submit_button("Add button", type="primary") and question.strip():
            store.add_quick_question(question)
            st.rerun(scope="fragment")


def _edit_notes() -> None:
    for note_id, title, text in store.notes():
        with st.expander(md(title)):
            st.markdown(md(text))
            if st.button("Delete this note", key=f"chat_note_delete_{note_id}"):
                store.delete_note(note_id)
                st.rerun(scope="fragment")
    with st.form("chat_note_add", clear_on_submit=True, border=False):
        title = st.text_input("Title, as you would ask it", max_chars=120,
                              placeholder="What is my rule for new money?")
        text = st.text_area("Your note", placeholder="New money goes to the fund furthest below its target.")
        if st.form_submit_button("Add note", type="primary"):
            store.add_note(title, text)
            st.rerun(scope="fragment")


def _ratings() -> None:
    rated = store.rated_questions()
    if not rated:
        st.markdown("No ratings yet. The thumbs are under each answer.")
        return
    wrong = [question for question, rating in rated if rating == 0]
    st.markdown(f"**{len(rated) - len(wrong)} of {len(rated)}** rated answers were right.")
    if wrong:
        st.markdown("To fix:\n" + "\n".join(f"- {md(q)}" for q in wrong))
        st.caption("To fix one, open the answer, then \"How was this worked out?\", then \"Teach the chat\".")
    st.caption("Deleting a conversation also deletes its ratings.")


@st.dialog("What can I ask?", width="large")
def show_help() -> None:
    examples, wording, numbers = st.tabs(["Questions to try", "How to word it", "All the numbers I know"])
    with examples:
        st.markdown("Click a question to ask it.")
        clicked = topic_cards(TOPICS, "help", per_row=4)
        if clicked:
            st.session_state[ASK] = clicked
            st.rerun()
    with wording:
        st.markdown("Start simple, for example *how much did I spend*. Then add any of these.")
        st.html(look.card("", body=look.table(pd.DataFrame(
            [("A time", "2025 · March 2025 · last year · since 2024 · 2024 vs 2025. No time means all years."),
             ("A name", "a category, store, fund, income source or trip"),
             ("A view", "by month · by category · each year · average per month"),
             ("An ID", "expense ID 456 · expense IDs 456 and 123 · transaction ID 78 · income ID 9"),
             ("A follow-up", "and in 2024? · how is that calculated? · show me the records")],
            columns=["Add", "For example"]))))
    with numbers:
        st.markdown("Use these words in your question. You can ask each of them for a time or a name.")
        try:
            metrics = get_semantic_layer().metrics.values()
        except (SemanticLayerMissing, RuntimeError, ValueError):
            return
        for group in GROUPS:
            labels = sorted(m.label for m in metrics if m.ask and m.group == group)
            if labels:
                st.html(f"<b>{group}</b>{look.words(labels)}")
