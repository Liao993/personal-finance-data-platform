"""The panel beside the chat: conversations, your question buttons, and help."""
from __future__ import annotations

import streamlit as st  # type: ignore
from backend import chat_backend as store
from backend.chat_backend import MAX_CONVERSATIONS, ChatStoreError, Conversation
from modules.money_chat.dialogs import ASK, show_help, show_setup
from modules.money_chat.show import md

OPEN = "money_chat_open"        # id of the open conversation; None = a new one
PROBLEM = "money_chat_problem"


def ask(question: str) -> None:
    st.session_state[ASK] = question


def _do(action, *args) -> None:
    """A button's change; a problem is shown on the page."""
    try:
        action(*args)
    except ChatStoreError as error:
        st.session_state[PROBLEM] = str(error)


def _open(conversation_id: int | None) -> None:
    st.session_state[OPEN] = conversation_id


def _delete(conversation_id: int) -> None:
    _do(store.delete_conversation, conversation_id)
    if st.session_state.get(OPEN) == conversation_id:
        _open(None)


def _heading(text: str, right: str = "") -> None:
    st.html(f"<div class='heading'>{text}<span>{right}</span></div>")


def _conversation(item: Conversation, is_open: bool) -> None:
    name, more = st.columns([6, 1], gap="xxsmall", vertical_alignment="center")
    with name.container(key="chat_open" if is_open else f"chat_{item.id}"):
        st.button(md(item.title), key=f"chat_go_{item.id}", width="stretch", type="tertiary",
                  on_click=_open, args=(item.id,), help=md(item.title))
    with more.popover("", icon=":material/more_vert:", type="tertiary",
                      key=f"chat_more_{item.id}"):
        with st.form(f"chat_rename_{item.id}", border=False):
            title = st.text_input("Name", item.title, max_chars=80)
            if st.form_submit_button("Rename"):
                _do(store.rename_conversation, item.id, title)
                st.rerun()
        st.button("Delete this conversation", key=f"chat_delete_{item.id}",
                  icon=":material/delete:", on_click=_delete, args=(item.id,))


def show_panel(conversations: list[Conversation]) -> None:
    with st.container(key="chat_panel", gap="xxsmall"):
        full = len(conversations) >= MAX_CONVERSATIONS
        st.button("New conversation", icon=":material/add:", width="stretch", type="primary",
                  key="chat_new", disabled=full, on_click=_open, args=(None,),
                  help=f"You have {MAX_CONVERSATIONS} conversations. Delete one to start another."
                  if full else None)
        if st.button("What can I ask?", icon=":material/lightbulb:", width="stretch",
                     type="tertiary", key="chat_help"):
            show_help()
        _heading("Conversations", f"{len(conversations)} of {MAX_CONVERSATIONS}")
        if not conversations:
            st.caption("Your first question starts one.")
        for item in conversations:
            _conversation(item, item.id == st.session_state.get(OPEN))
        _heading("My questions")
        for question_id, question in store.quick_questions():
            st.button(md(question), key=f"chat_quick_{question_id}", width="stretch", type="tertiary",
                      icon=":material/bolt:", on_click=ask, args=(question,), help=md(question))
        if st.button("Questions, notes, ratings", icon=":material/tune:", type="tertiary",
                     width="stretch", key="chat_setup",
                     help="Your own buttons and notes, and the answers you rated"):
            show_setup()
