import os

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

SCHEMA = """
CREATE TABLE IF NOT EXISTS conversations (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    number      serial UNIQUE,
    status      text NOT NULL DEFAULT 'bot' CHECK (status IN ('bot', 'waiting', 'operator')),
    created_at  timestamptz NOT NULL DEFAULT now(),
    updated_at  timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS messages (
    id              bigserial PRIMARY KEY,
    conversation_id uuid NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    sender          text NOT NULL CHECK (sender IN ('client', 'bot', 'operator', 'system')),
    text            text NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS messages_conversation_idx ON messages (conversation_id, id);
CREATE TABLE IF NOT EXISTS handoffs (
    id              bigserial PRIMARY KEY,
    conversation_id uuid NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    reason          text NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now(),
    closed_at       timestamptz
);
CREATE TABLE IF NOT EXISTS knowledge (
    id      serial PRIMARY KEY,
    page    text NOT NULL,
    title   text NOT NULL,
    content text NOT NULL
);
CREATE TABLE IF NOT EXISTS telegram_operators (
    chat_id bigint PRIMARY KEY
);
ALTER TABLE telegram_operators ADD COLUMN IF NOT EXISTS
    current_conversation uuid REFERENCES conversations(id) ON DELETE SET NULL;
CREATE TABLE IF NOT EXISTS telegram_links (
    chat_id         bigint NOT NULL,
    message_id      bigint NOT NULL,
    conversation_id uuid NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    PRIMARY KEY (chat_id, message_id)
);
"""

pool = ConnectionPool(
    os.getenv("DATABASE_URL", "postgresql://bot:bot@db:5432/bot"),
    kwargs={"row_factory": dict_row},
    open=False,
)


def init() -> None:
    pool.open(wait=True, timeout=30)
    with pool.connection() as conn:
        conn.execute(SCHEMA)


def query(sql: str, params: tuple = ()) -> list[dict]:
    with pool.connection() as conn:
        cur = conn.execute(sql, params)
        return cur.fetchall() if cur.description else []


def one(sql: str, params: tuple = ()) -> dict | None:
    rows = query(sql, params)
    return rows[0] if rows else None
