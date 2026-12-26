"""AI Chat: ask about your money in plain words, in up to five conversations.

Models on this computer only pick which number you mean or which explanation
fits; every amount comes from the database (modules/money_chat/route.py says who
answers what). Conversations are kept in the chat_* tables.
"""
from __future__ import annotations

import streamlit as st  # type: ignore
from backend import chat_backend as store
from backend.chat_backend import MAX_CONVERSATIONS, ChatStoreError, Message
from modules.money_chat.conversation import suggestions
from modules.money_chat.dialogs import ASK
from modules.money_chat.local_model import warm_up
from modules.money_chat.look import CSS
from modules.money_chat.reply import reply, today
from modules.money_chat.saved import read_entry, to_json
from modules.money_chat.semantic import SemanticLayerMissing, get_semantic_layer
from modules.money_chat.show import md, show_entry, show_how
from modules.money_chat.side_panel import OPEN, PROBLEM, ask, show_panel
from modules.money_chat.topics import TOPICS, topic_cards

# Shows the last question at the top of the chat box, so an answer is read from its start.
SCROLL = """<script>
{const box = document.querySelector('.st-key-chat_box');
const show = () => {
  const last = [...document.querySelectorAll('[class*="st-key-chat_said_"]')].pop();
  if (box && last) box.scrollTop += last.getBoundingClientRect().top - box.getBoundingClientRect().top - 12;
};
[0, 150, 500].forEach(wait => setTimeout(show, wait));  // the answer is drawn in steps
}
</script><!-- %s -->"""

def _rate(message_id: int, key: str) -> None:
    try:
        store.rate(message_id, st.session_state[key])
    except ChatStoreError as error:
        st.session_state[PROBLEM] = str(error)


def _under_answer(message: Message, entry: dict, is_last: bool) -> None:
    """Thumbs, where it comes from, when it was answered, and what to ask next."""
    if entry.get("request") or entry.get("maybe"):
        with st.container(horizontal=True, vertical_alignment="center", gap="small"):
            key = f"chat_rating_{message.id}"
            st.feedback("thumbs", key=key, default=message.rating, on_change=_rate,
                        args=(message.id, key))
            if (entry.get("answer") or entry.get("card")) and st.button(
                    "How was this worked out?", key=f"chat_source_{message.id}", type="tertiary",
                    icon=":material/data_object:"):
                show_how(entry)
            day = message.created_at.astimezone().date()
            seconds = entry.get("seconds", 0)
            st.caption((f"Answered in {seconds:.1f} s" if seconds >= 0.1 else "Answered at once")
                       + (f" · numbers of {day}, ask again for today's" if day != today() else ""))
    if not is_last:
        return
    chips = entry.get("maybe") or []
    if entry.get("request"):
        try:
            chips = suggestions(entry["request"], get_semantic_layer().metrics)
        except (SemanticLayerMissing, RuntimeError, ValueError):
            chips = []
        chips += getattr(entry["request"], "others", ())
    if chips:
        st.caption("Did you mean" if entry.get("maybe") else "Ask next")
        with st.container(horizontal=True, gap="small"):
            for i, text in enumerate(chips[:5]):
                st.button(md(text), key=f"chat_next_{message.id}_{i}", on_click=ask, args=(text,))


def _conversation(messages: list[Message]) -> list[dict]:
    entries = [read_entry(m.content) for m in messages]
    for i, (message, entry) in enumerate(zip(messages, entries)):
        if message.role == "user":
            with st.container(key=f"chat_said_{message.id}"):
                st.markdown(md(entry["text"]))
        else:
            with st.container(key=f"chat_reply_{message.id}"):
                show_entry(entry)
                _under_answer(message, entry, i == len(messages) - 1)
    return entries


def _save_question(question: str) -> None:
    """Saved before it is answered, so a question is never lost."""
    try:
        if st.session_state[OPEN] is None:
            st.session_state[OPEN] = store.start_conversation(question)
        store.add_message(st.session_state[OPEN], "user", {"text": question})
    except ChatStoreError as error:
        st.session_state[PROBLEM] = str(error)


def chat_page() -> None:
    st.set_page_config(page_title="AI Chat", page_icon="💬", layout="wide")
    if "money_chat_started" not in st.session_state:  # the page was just opened
        st.session_state["money_chat_started"] = True
        warm_up()
    st.html(CSS)
    st.title("Your AI money assistant")
    st.markdown(":gray[Ask about your spending, savings, investments and the rules behind them. Everything "
                "stays on this computer.]")
    try:
        conversations = store.conversations()
    except ChatStoreError as error:
        st.error(str(error))
        return
    if st.session_state.get(OPEN) not in {c.id for c in conversations}:  # new, or deleted elsewhere
        st.session_state[OPEN] = None
        if len(conversations) >= MAX_CONVERSATIONS:
            st.session_state[OPEN] = conversations[0].id

    messages = store.messages(st.session_state[OPEN]) if st.session_state[OPEN] else []
    waiting = bool(messages) and messages[-1].role == "user"
    panel, chat = st.columns([1, 3], gap="medium")
    with panel:
        show_panel(conversations)
    with chat:
        # The box scrolls inside and the input stays below it, so the page looks the
        # same for the first question and the tenth.
        box = st.container(key="chat_box", height=560, border=True, autoscroll=False)
        question = st.chat_input("Ask a question, for example: how much did I spend on groceries in 2025?",
                                 key="chat_input", disabled=waiting)
    question = question or st.session_state.pop(ASK, None)
    if question and not waiting:
        _save_question(question)
        st.rerun()

    with box:
        if PROBLEM in st.session_state:
            st.warning(st.session_state.pop(PROBLEM))
        if not messages:
            st.markdown("#### What would you like to know?")
            clicked = topic_cards(TOPICS[:4], "start")
            if clicked:
                ask(clicked)
                st.rerun()
            return
        entries = _conversation(messages)
        st.html(SCROLL % messages[-1].id, unsafe_allow_javascript=True)
        if waiting:
            with st.spinner("Looking it up. The first answer after a restart takes longer."):
                entry = reply(entries[-1]["text"], entries)
                store.add_message(st.session_state[OPEN], "assistant", to_json(entry))
            st.rerun()


chat_page()
