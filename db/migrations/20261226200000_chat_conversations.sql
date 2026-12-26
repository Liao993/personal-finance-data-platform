-- migrate:up
-- AI Chat keeps conversations, your own quick questions and your own notes
-- (2026-12-26). New tables only; no existing row changes. Everything stays
-- in this database: nothing here is read by a report or sent anywhere.
--
-- * chat_conversations: the page keeps a few (chat_backend.MAX_CONVERSATIONS)
--   and asks which one to delete; it never deletes one by itself.
-- * chat_messages.content: the question, or the answer as it was shown (JSON,
--   so an old answer keeps the numbers of its day). rating: 1 = right, 0 = not.
-- * chat_quick_questions: your own question buttons.
-- * chat_notes: your own explanations (an investment idea, a house rule), found
--   by meaning like the written cards and shown word for word.

CREATE TABLE chat_conversations (
    id          SERIAL       PRIMARY KEY,
    title       VARCHAR(80)  NOT NULL,
    created_at  TIMESTAMPTZ  NOT NULL DEFAULT now(),
    updated_at  TIMESTAMPTZ  NOT NULL DEFAULT now(),
    CONSTRAINT chk_chat_conversations_title CHECK (btrim(title) <> '')
);

CREATE TABLE chat_messages (
    id               SERIAL       PRIMARY KEY,
    conversation_id  INTEGER      NOT NULL REFERENCES chat_conversations (id) ON DELETE CASCADE,
    role             VARCHAR(10)  NOT NULL,
    content          JSONB        NOT NULL,
    rating           SMALLINT,
    created_at       TIMESTAMPTZ  NOT NULL DEFAULT now(),
    CONSTRAINT chk_chat_messages_role CHECK (role IN ('user', 'assistant')),
    CONSTRAINT chk_chat_messages_rating CHECK (rating IS NULL OR (rating IN (0, 1) AND role = 'assistant'))
);
CREATE INDEX idx_chat_messages_conversation ON chat_messages (conversation_id, id);

CREATE TABLE chat_quick_questions (
    id          SERIAL        PRIMARY KEY,
    question    VARCHAR(200)  NOT NULL UNIQUE,
    created_at  TIMESTAMPTZ   NOT NULL DEFAULT now(),
    CONSTRAINT chk_chat_quick_questions CHECK (btrim(question) <> '')
);

CREATE TABLE chat_notes (
    id          SERIAL        PRIMARY KEY,
    title       VARCHAR(120)  NOT NULL UNIQUE,
    answer      TEXT          NOT NULL,
    created_at  TIMESTAMPTZ   NOT NULL DEFAULT now(),
    CONSTRAINT chk_chat_notes CHECK (btrim(title) <> '' AND btrim(answer) <> '')
);

COMMENT ON TABLE chat_conversations IS 'AI Chat: the saved conversations.';
COMMENT ON TABLE chat_messages IS 'AI Chat: questions, and answers as they were shown (JSON).';
COMMENT ON COLUMN chat_messages.rating IS '1 = you said the answer was right, 0 = not right.';
COMMENT ON TABLE chat_quick_questions IS 'AI Chat: your own question buttons.';
COMMENT ON TABLE chat_notes IS 'AI Chat: your own explanations, shown word for word.';

-- migrate:down
DROP TABLE IF EXISTS chat_notes;
DROP TABLE IF EXISTS chat_quick_questions;
DROP TABLE IF EXISTS chat_messages;
DROP TABLE IF EXISTS chat_conversations;
