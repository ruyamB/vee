"""Storage. Uses Postgres (Neon) when DATABASE_URL is set, otherwise a local SQLite file.

Queries are written once with `?` placeholders; the Postgres wrapper translates them.
"""
import os
import re
import sqlite3
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

IntegrityError = (sqlite3.IntegrityError, psycopg.IntegrityError)

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  id TEXT PRIMARY KEY,
  email TEXT NOT NULL UNIQUE,
  password_hash TEXT NOT NULL,
  age_confirmed_at TEXT NOT NULL,
  adult_mode INTEGER NOT NULL DEFAULT 0,
  adult_locked INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
  token TEXT PRIMARY KEY,
  user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  expires_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS personas (
  id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  personality TEXT NOT NULL DEFAULT '',
  style TEXT NOT NULL DEFAULT '',
  boundaries TEXT NOT NULL DEFAULT '',
  examples TEXT NOT NULL DEFAULT '',
  appearance TEXT NOT NULL DEFAULT '',
  brain TEXT NOT NULL DEFAULT '',
  preferences TEXT NOT NULL DEFAULT '',
  locked INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS memories (
  id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  persona_key TEXT NOT NULL,
  kind TEXT NOT NULL,
  content TEXT NOT NULL,
  weight INTEGER NOT NULL,
  at DOUBLE PRECISION NOT NULL,
  adult INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS activity (
  user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  persona_key TEXT NOT NULL,
  at DOUBLE PRECISION NOT NULL,
  PRIMARY KEY (user_id, persona_key)
);
CREATE TABLE IF NOT EXISTS cache_seen (
  user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  reply TEXT NOT NULL,
  PRIMARY KEY (user_id, reply)
);
CREATE TABLE IF NOT EXISTS security_events (
  id {serial},
  user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  kind TEXT NOT NULL,
  at DOUBLE PRECISION NOT NULL
);
CREATE TABLE IF NOT EXISTS route_stats (
  day TEXT NOT NULL,
  route TEXT NOT NULL,
  n INTEGER NOT NULL,
  PRIMARY KEY (day, route)
);
CREATE TABLE IF NOT EXISTS usage (
  scope TEXT NOT NULL,
  day TEXT NOT NULL,
  used INTEGER NOT NULL,
  PRIMARY KEY (scope, day)
);
CREATE TABLE IF NOT EXISTS onboarding (
  user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  state TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
  id {serial},
  user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  persona_key TEXT NOT NULL,
  role TEXT NOT NULL,
  content TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS threads (
  user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  persona_key TEXT NOT NULL,
  summary TEXT NOT NULL DEFAULT '',
  summary_cursor BIGINT NOT NULL DEFAULT 0,
  facts_cursor BIGINT NOT NULL DEFAULT 0,
  PRIMARY KEY (user_id, persona_key)
);
CREATE TABLE IF NOT EXISTS facts (
  id {serial},
  user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  content TEXT NOT NULL,
  UNIQUE (user_id, content)
);
CREATE TABLE IF NOT EXISTS chat_days (
  user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  day TEXT NOT NULL,
  n INTEGER NOT NULL,
  PRIMARY KEY (user_id, day)
);
CREATE TABLE IF NOT EXISTS bond (
  user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  persona_key TEXT NOT NULL,
  likeness DOUBLE PRECISION NOT NULL,
  rude_streak INTEGER NOT NULL DEFAULT 0,
  heat INTEGER NOT NULL DEFAULT 0,
  locked_until DOUBLE PRECISION NOT NULL DEFAULT 0,
  scene TEXT NOT NULL DEFAULT '',
  scene_turns INTEGER NOT NULL DEFAULT 0,
  scene_at DOUBLE PRECISION NOT NULL DEFAULT 0,
  pitched_at DOUBLE PRECISION NOT NULL DEFAULT 0,
  red_at DOUBLE PRECISION NOT NULL DEFAULT 0,
  last_day TEXT NOT NULL DEFAULT '',
  pitched_turns INTEGER NOT NULL DEFAULT 15,
  PRIMARY KEY (user_id, persona_key)
);
"""

_pools: dict[str, ConnectionPool] = {}


def db_path() -> str:
    return os.environ.get("DATABASE_PATH", "filthbot.db")


def db_url() -> str:
    return os.environ.get("DATABASE_URL", "")


class _Postgres:
    def __init__(self, conn):
        self.conn = conn

    @staticmethod
    def _sql(sql: str) -> str:
        if "INSERT OR IGNORE" in sql:
            sql = sql.replace("INSERT OR IGNORE", "INSERT") + " ON CONFLICT DO NOTHING"
        return re.sub(r"\?", "%s", sql)

    def execute(self, sql: str, params=()):
        return self.conn.execute(self._sql(sql), params)

    def executemany(self, sql: str, rows):
        with self.conn.cursor() as cur:
            cur.executemany(self._sql(sql), rows)


def _migrate_sqlite(db) -> None:
    def cols(table):
        return [r["name"] for r in db.execute(f"PRAGMA table_info({table})")]

    if "adult_locked" not in cols("users"):
        db.execute("ALTER TABLE users ADD COLUMN adult_locked INTEGER NOT NULL DEFAULT 0")
    have = cols("personas")
    for col in ("examples", "appearance", "brain", "preferences"):
        if col not in have:
            db.execute(f"ALTER TABLE personas ADD COLUMN {col} TEXT NOT NULL DEFAULT ''")
    if "locked" not in have:
        db.execute("ALTER TABLE personas ADD COLUMN locked INTEGER NOT NULL DEFAULT 0")
        # A Vee that existed before onboarding did counts as that user's finished one.
        db.execute("UPDATE personas SET locked = 1 WHERE id IN"
                   " (SELECT MIN(id) FROM personas WHERE name = 'Vee' GROUP BY user_id)")


def init_db() -> None:
    if db_url():
        with get_db() as db:
            db.execute(SCHEMA.format(serial="BIGSERIAL PRIMARY KEY"))
    else:
        with get_db() as db:
            db.executescript(SCHEMA.format(serial="INTEGER PRIMARY KEY AUTOINCREMENT"))
            _migrate_sqlite(db)
    with get_db() as db:
        db.execute("CREATE UNIQUE INDEX IF NOT EXISTS one_locked_persona ON personas (user_id) WHERE locked = 1")


@contextmanager
def get_db():
    url = db_url()
    if url:
        if url not in _pools:
            _pools[url] = ConnectionPool(
                url, min_size=0, max_size=int(os.environ.get("DB_POOL_MAX", "10")), open=True, check=ConnectionPool.check_connection,
                kwargs={"row_factory": dict_row, "prepare_threshold": None},
            )
        with _pools[url].connection() as conn:  # commits on success, rolls back on error
            yield _Postgres(conn)
        return
    conn = sqlite3.connect(db_path())
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()
