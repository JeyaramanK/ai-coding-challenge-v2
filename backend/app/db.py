"""SQLite persistence. One short-lived connection per unit of work.

All queries are parameterized. JSON blobs hold nested structures (challenge
definitions, test results, score breakdowns) - fine for a single-node demo.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from .config import settings

_SCHEMA = """
CREATE TABLE IF NOT EXISTS challenges (
    id TEXT PRIMARY KEY,
    data TEXT NOT NULL,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    token TEXT NOT NULL,
    challenge_id TEXT NOT NULL REFERENCES challenges(id),
    candidate_name TEXT NOT NULL,
    persona TEXT,
    synthetic INTEGER NOT NULL DEFAULT 0,
    lang TEXT NOT NULL,
    status TEXT NOT NULL,          -- active | completed
    phase TEXT NOT NULL,           -- solve | debug | done
    started_at REAL NOT NULL,
    ends_at REAL NOT NULL,
    finished_at REAL,
    code TEXT NOT NULL,
    ai_seen_code TEXT,
    pre_bug_code TEXT,
    injected_bug TEXT,
    summary TEXT NOT NULL DEFAULT '',
    tokens_used INTEGER NOT NULL DEFAULT 0,
    ai_locked INTEGER NOT NULL DEFAULT 0,
    score TEXT,
    override TEXT
);
CREATE TABLE IF NOT EXISTS prompts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL REFERENCES sessions(id),
    seq INTEGER NOT NULL,
    phase TEXT NOT NULL,
    text TEXT NOT NULL,
    reply TEXT NOT NULL,
    code TEXT,
    applied INTEGER NOT NULL DEFAULT 0,
    tokens_in INTEGER NOT NULL,
    tokens_cached INTEGER NOT NULL,
    tokens_out INTEGER NOT NULL,
    total_tokens INTEGER NOT NULL,
    baseline_tokens INTEGER NOT NULL,
    saved_tokens INTEGER NOT NULL,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    latency_ms INTEGER NOT NULL,
    features TEXT NOT NULL,
    hints TEXT NOT NULL,
    context_parts TEXT NOT NULL,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL REFERENCES sessions(id),
    source TEXT NOT NULL,          -- ai | manual | inject | starter
    code TEXT NOT NULL,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL REFERENCES sessions(id),
    phase TEXT NOT NULL,
    kind TEXT NOT NULL,            -- run | submit | inject | final
    code TEXT NOT NULL,
    results TEXT NOT NULL,
    public_rate REAL,
    hidden_rate REAL,
    debug_rate REAL,
    regression_rate REAL,
    error TEXT,
    after_prompt_seq INTEGER NOT NULL,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS integrity (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL REFERENCES sessions(id),
    type TEXT NOT NULL,
    detail TEXT NOT NULL,
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_prompts_session ON prompts(session_id, seq);
CREATE INDEX IF NOT EXISTS ix_runs_session ON runs(session_id, id);
CREATE INDEX IF NOT EXISTS ix_sessions_challenge ON sessions(challenge_id);
"""

# SQLite serializes writers anyway; the lock keeps read-modify-write sequences
# in the service layer atomic across FastAPI's threadpool workers.
write_lock = threading.RLock()


def _connect(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path, timeout=10, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    """Yield a connection inside a transaction (commit on success)."""
    conn = _connect(settings.db_path)
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def init_db() -> None:
    """Create tables if missing (idempotent)."""
    settings.db_path.parent.mkdir(parents=True, exist_ok=True)
    with connect() as conn:
        conn.executescript(_SCHEMA)


def dumps(value: Any) -> str:
    """Stable JSON encoding for blob columns."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def loads(raw: str | None) -> Any:
    return json.loads(raw) if raw else None


def row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(row) if row is not None else None
