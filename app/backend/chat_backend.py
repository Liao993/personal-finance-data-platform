"""AI Chat's own tables: conversations, messages, quick questions and notes."""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime

import psycopg2  # type: ignore

from utils.connection import get_db_connection

MAX_CONVERSATIONS = 5
MAX_QUICK_QUESTIONS = 8
TITLE_LENGTH = 40


class ChatStoreError(RuntimeError):
    """The chat tables could not be read or written."""


@dataclass(frozen=True)
class Conversation:
    id: int
    title: str
    updated_at: datetime


@dataclass(frozen=True)
class Message:
    id: int
    role: str
    content: dict
    rating: int | None
    created_at: datetime


def _run(sql: str, params=()) -> list[tuple]:
    conn = get_db_connection()
    if not conn:
        raise ChatStoreError("Database connection failed.")
    try:
        with conn, conn.cursor() as cursor:
            cursor.execute(sql, params)
            return cursor.fetchall() if cursor.description else []
    except psycopg2.errors.UniqueViolation as error:
        raise ChatStoreError("You already have this one.") from error
    except psycopg2.errors.UndefinedTable as error:
        raise ChatStoreError("The chat tables do not exist yet. Run ./dev.sh migrate "
                             "(or ./prod.sh deploy).") from error
    except psycopg2.Error as error:
        raise ChatStoreError(str(error)) from error
    finally:
        conn.close()


def title_from(question: str) -> str:
    """The first question, cut at a word."""
    text = " ".join(question.split())
    if len(text) <= TITLE_LENGTH:
        return text
    return text[:TITLE_LENGTH].rsplit(" ", 1)[0].rstrip(",.;:") + "…"


# --- conversations ------------------------------------------------------------

def conversations() -> list[Conversation]:
    """Newest first."""
    return [Conversation(*row) for row in _run(
        "SELECT id, title, updated_at FROM chat_conversations ORDER BY updated_at DESC, id DESC")]


def start_conversation(question: str) -> int:
    rows = _run("""INSERT INTO chat_conversations (title)
                   SELECT %s WHERE (SELECT count(*) FROM chat_conversations) < %s
                   RETURNING id""", (title_from(question), MAX_CONVERSATIONS))
    if not rows:
        raise ChatStoreError(f"You have {MAX_CONVERSATIONS} conversations. Delete one to start another.")
    return rows[0][0]


def rename_conversation(conversation_id: int, title: str) -> None:
    title = " ".join(title.split())[:80]
    if title:
        _run("UPDATE chat_conversations SET title = %s WHERE id = %s", (title, conversation_id))


def delete_conversation(conversation_id: int) -> None:
    _run("DELETE FROM chat_conversations WHERE id = %s", (conversation_id,))


def messages(conversation_id: int) -> list[Message]:
    return [Message(*row) for row in _run(
        """SELECT id, role, content, rating, created_at FROM chat_messages
           WHERE conversation_id = %s ORDER BY id""", (conversation_id,))]


def add_message(conversation_id: int, role: str, content: dict) -> None:
    _run("""WITH added AS (
                INSERT INTO chat_messages (conversation_id, role, content) VALUES (%s, %s, %s))
            UPDATE chat_conversations SET updated_at = now() WHERE id = %s""",
         (conversation_id, role, json.dumps(content, allow_nan=False), conversation_id))


def rate(message_id: int, rating: int | None) -> None:
    _run("UPDATE chat_messages SET rating = %s WHERE id = %s", (rating, message_id))


def rated_questions() -> list[tuple[str, int]]:
    """(question, rating) of every answer you rated, newest first."""
    return _run("""SELECT q.content ->> 'text', a.rating
                   FROM chat_messages a
                   JOIN LATERAL (SELECT content FROM chat_messages
                                 WHERE conversation_id = a.conversation_id AND id < a.id AND role = 'user'
                                 ORDER BY id DESC LIMIT 1) q ON TRUE
                   WHERE a.rating IS NOT NULL ORDER BY a.id DESC""")


# --- your own buttons and notes -----------------------------------------------

def quick_questions() -> list[tuple[int, str]]:
    return _run("SELECT id, question FROM chat_quick_questions ORDER BY id")


def add_quick_question(question: str) -> None:
    question = " ".join(question.split())
    if not question:
        return
    if len(question) > 200:
        raise ChatStoreError("Keep a question under 200 characters.")
    if not _run("""INSERT INTO chat_quick_questions (question)
                   SELECT %s WHERE (SELECT count(*) FROM chat_quick_questions) < %s
                   RETURNING id""", (question, MAX_QUICK_QUESTIONS)):
        raise ChatStoreError(f"You have {MAX_QUICK_QUESTIONS} buttons. Remove one first.")


def delete_quick_question(question_id: int) -> None:
    _run("DELETE FROM chat_quick_questions WHERE id = %s", (question_id,))


def notes() -> list[tuple[int, str, str]]:
    """(id, title, text)."""
    return _run("SELECT id, title, answer FROM chat_notes ORDER BY title")


def add_note(title: str, text: str) -> None:
    title, text = " ".join(title.split()), text.strip()
    if not title or not text:
        raise ChatStoreError("Fill in both the title and the text.")
    if len(title) > 120:
        raise ChatStoreError("Keep the title under 120 characters.")
    _run("INSERT INTO chat_notes (title, answer) VALUES (%s, %s)", (title, text))


def delete_note(note_id: int) -> None:
    _run("DELETE FROM chat_notes WHERE id = %s", (note_id,))
