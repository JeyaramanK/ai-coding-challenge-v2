"""Challenge storage and lookup. Definitions are validated by ``ChallengeIn`` before storage."""

from __future__ import annotations

import json
import secrets
from functools import lru_cache
from typing import Any

from .. import db
from ..clock import now
from ..config import BASE_DIR
from ..schemas import ChallengeIn

SEED_ID = "merge-intervals"
SEED_INVITE = "MERGE-DEMO"


class NotFound(LookupError):
    pass


def _store(conn: Any, cid: str, data: dict[str, Any]) -> None:
    conn.execute("INSERT OR REPLACE INTO challenges (id, data, created_at) VALUES (?,?,?)", (cid, db.dumps(data), now()))
    _get_cached.cache_clear()


def create(payload: ChallengeIn, *, cid: str | None = None, invite: str | None = None) -> dict[str, Any]:
    data = payload.model_dump(mode="json")
    data["id"] = cid or secrets.token_hex(4)
    data["invite_code"] = invite or f"PF-{secrets.token_hex(3).upper()}"
    data["status"] = "live"
    with db.write_lock, db.connect() as conn:
        _store(conn, data["id"], data)
    return data


def update(cid: str, payload: ChallengeIn) -> dict[str, Any]:
    current = get(cid)
    data = payload.model_dump(mode="json")
    data.update({"id": cid, "invite_code": current["invite_code"], "status": current.get("status", "live")})
    with db.write_lock, db.connect() as conn:
        _store(conn, cid, data)
    return data


@lru_cache(maxsize=64)
def _get_cached(cid: str) -> str:
    with db.connect() as conn:
        row = conn.execute("SELECT data FROM challenges WHERE id = ?", (cid,)).fetchone()
    if row is None:
        raise NotFound(cid)
    return str(row["data"])


def get(cid: str) -> dict[str, Any]:
    """Return a fresh copy (callers may not mutate the cache)."""
    return json.loads(_get_cached(cid))  # type: ignore[no-any-return]


def get_by_invite(code: str) -> dict[str, Any]:
    with db.connect() as conn:
        rows = conn.execute("SELECT id, data FROM challenges").fetchall()
    for row in rows:
        data = json.loads(row["data"])
        if secrets.compare_digest(str(data.get("invite_code", "")).upper(), code.strip().upper()):
            return data  # type: ignore[no-any-return]
    raise NotFound(code)


def list_all() -> list[dict[str, Any]]:
    with db.connect() as conn:
        rows = conn.execute(
            """SELECT c.id, c.data, c.created_at,
                      (SELECT COUNT(*) FROM sessions s WHERE s.challenge_id = c.id) AS sessions,
                      (SELECT COUNT(*) FROM sessions s WHERE s.challenge_id = c.id AND s.status = 'completed') AS completed
               FROM challenges c ORDER BY c.created_at"""
        ).fetchall()
    out = []
    for r in rows:
        d = json.loads(r["data"])
        out.append({
            "id": d["id"], "title": d["title"], "summary": d.get("summary", ""), "difficulty": d["difficulty"],
            "languages": d["languages"], "time_limit_s": d["time_limit_s"], "token_budget": d["token_budget"],
            "invite_code": d["invite_code"], "tests": {k: sum(1 for t in d["tests"] if t["kind"] == k) for k in ("public", "hidden", "debug")},
            "bugs": len(d.get("bugs", [])), "sessions": r["sessions"], "completed": r["completed"], "created_at": r["created_at"],
        })
    return out


def seed_payload() -> ChallengeIn:
    raw = (BASE_DIR / "seeds" / "merge_intervals.json").read_text(encoding="utf-8")
    return ChallengeIn.model_validate_json(raw)


def ensure_seed() -> None:
    """Insert the demo challenge on first boot (idempotent)."""
    try:
        get(SEED_ID)
    except NotFound:
        create(seed_payload(), cid=SEED_ID, invite=SEED_INVITE)
