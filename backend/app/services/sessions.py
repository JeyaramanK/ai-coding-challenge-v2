"""Session lifecycle: join -> prompt/apply/run -> submit -> (bug injected) -> debug -> finish.

All candidate-visible state is derived here so the API layer stays thin. Hidden-test
names and the injected bug's identity never reach candidate responses.
"""

from __future__ import annotations

import logging
import math
import secrets
from typing import Any

from .. import db
from ..clock import now
from ..providers import ProviderError, ProviderRequest, get_provider
from ..types import MeterState, ScoreCard
from . import analysis, challenges, context, executor, injector, scoring

log = logging.getLogger(__name__)

CACHED_TOKEN_WEIGHT = 0.1  # cached input counts at 10% toward the budget, mirroring provider pricing


class ServiceError(Exception):
    """Expected, user-facing failure. ``status`` maps to the HTTP status code."""

    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status = status


# --------------------------------------------------------------------------- loading

def _session(conn: Any, session_id: str) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
    if row is None:
        raise ServiceError("Session not found", 404)
    s = dict(row)
    s["injected_bug"] = db.loads(s["injected_bug"])
    s["score"] = db.loads(s["score"])
    s["override"] = db.loads(s["override"])
    return s


def _prompts(conn: Any, session_id: str) -> list[dict[str, Any]]:
    rows = conn.execute("SELECT * FROM prompts WHERE session_id = ? ORDER BY seq", (session_id,)).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["features"] = db.loads(d["features"])
        d["hints"] = db.loads(d["hints"])
        d["context_parts"] = db.loads(d["context_parts"])
        out.append(d)
    return out


def _runs(conn: Any, session_id: str) -> list[dict[str, Any]]:
    rows = conn.execute("SELECT * FROM runs WHERE session_id = ? ORDER BY id", (session_id,)).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["results"] = db.loads(d["results"])
        out.append(d)
    return out


def _integrity(conn: Any, session_id: str) -> list[dict[str, Any]]:
    return [dict(r) for r in conn.execute(
        "SELECT * FROM integrity WHERE session_id = ? ORDER BY id", (session_id,)).fetchall()]


def authorize(session_id: str, token: str | None) -> None:
    """Constant-time check of the per-session bearer token."""
    with db.connect() as conn:
        row = conn.execute("SELECT token FROM sessions WHERE id = ?", (session_id,)).fetchone()
    if row is None or not token or not secrets.compare_digest(row["token"], token):
        raise ServiceError("Invalid session token", 401)


# --------------------------------------------------------------------------- meter

def meter(session: dict[str, Any], prompts: list[dict[str, Any]], challenge: dict[str, Any]) -> MeterState:
    budget = int(challenge["token_budget"])
    used = int(session["tokens_used"])
    remaining = max(0, budget - used)
    pct = used / budget if budget else 1.0
    warn, crit = challenge.get("warn_levels", [0.7, 0.9])
    level = "exhausted" if remaining == 0 else "critical" if pct >= crit else "warn" if pct >= warn else "ok"
    avg = int(sum(p["total_tokens"] for p in prompts) / len(prompts)) if prompts else 0
    warning = None
    if level == "exhausted":
        warning = "Token budget exhausted. The assistant is locked; you can still edit code, run tests and submit."
    elif level == "critical":
        warning = f"Over {crit:.0%} of your budget used. About {remaining:,} tokens left."
    elif level == "warn":
        warning = f"{pct:.0%} of your budget used. Prompt deliberately."
    if prompts and avg and prompts[-1]["total_tokens"] > 2 * avg and len(prompts) >= 3:
        spike = f"Last request used {prompts[-1]['total_tokens']:,} tokens ({prompts[-1]['total_tokens'] / avg:.1f}x your average)."
        warning = f"{warning} {spike}" if warning else spike
    return MeterState(
        budget=budget, used=used, remaining=remaining, pct=round(pct, 4), level=level,  # type: ignore[typeddict-item]
        requests=len(prompts), avg_per_request=avg,
        est_prompts_left=(remaining // avg) if avg else 0,
        trend=[p["total_tokens"] for p in prompts[-12:]],
        saved_total=sum(p["saved_tokens"] for p in prompts),
        baseline_total=sum(p["baseline_tokens"] for p in prompts),
        locked=bool(session["ai_locked"]) or remaining == 0,
        warning=warning,
    )


# --------------------------------------------------------------------------- views

def _visible_kinds(phase: str) -> set[str]:
    return {"public", "debug"} if phase in {"debug", "done"} else {"public"}


def _candidate_run(run: dict[str, Any], phase: str) -> dict[str, Any]:
    """Strip hidden-test detail: candidates see counts, never names or inputs."""
    visible = _visible_kinds(phase)
    hidden = [r for r in run["results"] if r["kind"] == "hidden"]
    return {
        "id": run["id"], "phase": run["phase"], "kind": run["kind"], "created_at": run["created_at"],
        "error": run["error"],
        "results": [r for r in run["results"] if r["kind"] in visible],
        "hidden_summary": {"passed": sum(r["passed"] for r in hidden), "total": len(hidden)} if hidden else None,
        "public_rate": run["public_rate"], "debug_rate": run["debug_rate"],
    }


def _prompt_view(p: dict[str, Any]) -> dict[str, Any]:
    keys = ("seq", "phase", "text", "reply", "code", "applied", "tokens_in", "tokens_cached", "tokens_out",
            "total_tokens", "baseline_tokens", "saved_tokens", "provider", "model", "latency_ms", "hints",
            "context_parts", "created_at")
    return {k: p[k] for k in keys}


def candidate_state(session_id: str) -> dict[str, Any]:
    """Everything the workspace needs to render (also used to restore after refresh)."""
    with db.connect() as conn:
        s = _session(conn, session_id)
        prompts, runs = _prompts(conn, session_id), _runs(conn, session_id)
        snaps = conn.execute(
            "SELECT id, source, created_at, length(code) AS size FROM snapshots WHERE session_id = ? ORDER BY id",
            (session_id,)).fetchall()
    ch = challenges.get(s["challenge_id"])
    bug = s["injected_bug"]
    return {
        "session": {
            "id": s["id"], "candidate_name": s["candidate_name"], "lang": s["lang"], "status": s["status"],
            "phase": s["phase"], "started_at": s["started_at"], "ends_at": s["ends_at"], "server_now": now(),
            "code": s["code"],
        },
        "challenge": {
            "id": ch["id"], "title": ch["title"], "statement_md": ch["statement_md"], "difficulty": ch["difficulty"],
            "entrypoint": ch["entrypoint"][s["lang"]], "time_limit_s": ch["time_limit_s"],
            "per_request_cap": ch["per_request_cap"],
            "public_tests": [
                {"name": t["name"], "args": t["args"], "expected": t["expected"], "description": t.get("description", "")}
                for t in ch["tests"] if t["kind"] == "public"
            ],
            "hidden_count": sum(1 for t in ch["tests"] if t["kind"] == "hidden"),
        },
        "debug": None if not bug else {
            "message": "A regression was introduced into your code after your first passing submission. Find it, fix it, and resubmit.",
            "failing_tests": [
                {"name": t["name"], "args": t["args"], "expected": t["expected"], "description": t.get("description", "")}
                for t in ch["tests"] if t["kind"] == "debug"
            ],
        },
        "meter": meter(s, prompts, ch),
        "prompts": [_prompt_view(p) for p in prompts],
        "runs": [_candidate_run(r, s["phase"]) for r in runs],
        "snapshots": [dict(r) for r in snaps],
        "provider": get_provider().name,
    }


# --------------------------------------------------------------------------- lifecycle

def join(invite_code: str, candidate_name: str, lang: str, *, synthetic: bool = False, persona: str | None = None) -> dict[str, str]:
    ch = challenges.get_by_invite(invite_code)
    if lang not in ch["languages"]:
        raise ServiceError(f"{lang} is not enabled for this challenge", 422)
    sid = secrets.token_hex(8)
    token = secrets.token_urlsafe(24)
    t = now()
    with db.write_lock, db.connect() as conn:
        conn.execute(
            """INSERT INTO sessions (id, token, challenge_id, candidate_name, persona, synthetic, lang, status, phase,
                   started_at, ends_at, code) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            (sid, token, ch["id"], candidate_name.strip(), persona, int(synthetic), lang, "active", "solve",
             t, t + ch["time_limit_s"], ch["starter_code"][lang]),
        )
        conn.execute("INSERT INTO snapshots (session_id, source, code, created_at) VALUES (?,?,?,?)",
                     (sid, "starter", ch["starter_code"][lang], t))
    log.info("session_joined", extra={"session_id": sid, "challenge_id": ch["id"]})
    return {"session_id": sid, "token": token}


def _require_active(s: dict[str, Any]) -> None:
    if s["status"] != "active":
        raise ServiceError("This session has ended.", 409)
    if now() > s["ends_at"]:
        raise ServiceError("Time is up. Your session has been submitted.", 409)


def expire_if_due(session_id: str) -> bool:
    """Auto-finish a session whose timer ran out. Returns True when it did."""
    with db.connect() as conn:
        s = _session(conn, session_id)
    if s["status"] == "active" and now() > s["ends_at"]:
        finish(session_id, reason="timeout")
        return True
    return False


def autosave(session_id: str, code: str, source: str = "manual") -> dict[str, Any]:
    expire_if_due(session_id)
    with db.write_lock, db.connect() as conn:
        s = _session(conn, session_id)
        _require_active(s)
        if code != s["code"]:
            conn.execute("UPDATE sessions SET code = ? WHERE id = ?", (code, session_id))
            last = conn.execute("SELECT code FROM snapshots WHERE session_id = ? ORDER BY id DESC LIMIT 1",
                                (session_id,)).fetchone()
            if last is None or last["code"] != code:
                conn.execute("INSERT INTO snapshots (session_id, source, code, created_at) VALUES (?,?,?,?)",
                             (session_id, source, code, now()))
    return {"saved_at": now()}


def _prompt_context(s: dict[str, Any], prompts: list[dict[str, Any]], runs: list[dict[str, Any]],
                    ch: dict[str, Any], text: str, code: str) -> tuple[Any, Any, list[Any]]:
    test_names = [t["name"] for t in ch["tests"] if t["kind"] in _visible_kinds(s["phase"])]
    features = analysis.analyze_prompt(text, code, ch["statement_md"], test_names)
    last_run = runs[-1] if runs else None
    built = context.build_context(
        challenge=ch, lang=s["lang"], prompt=text, editor_code=code, ai_seen_code=s["ai_seen_code"],
        history=prompts, last_run=last_run, visible_kinds=_visible_kinds(s["phase"]),
    )
    last_seq = prompts[-1]["seq"] if prompts else 0
    since_run = last_seq - (last_run["after_prompt_seq"] if last_run else 0)
    recent = sum(1 for p in prompts if now() - p["created_at"] <= 60)
    failing = [r["name"] for r in (last_run["results"] if last_run else [])
               if not r["passed"] and r["kind"] in _visible_kinds(s["phase"])]
    hints = analysis.efficiency_hints(
        features, phase=s["phase"], per_request_cap=ch["per_request_cap"], context_tokens=built["est_input_tokens"],
        prompts_since_last_run=since_run, recent_prompt_count_60s=recent, last_failing=failing,
    )
    return features, built, hints


def hint_preview(session_id: str, text: str, code: str) -> dict[str, Any]:
    """Live pre-send estimate + hints (no tokens spent)."""
    with db.connect() as conn:
        s = _session(conn, session_id)
        prompts, runs = _prompts(conn, session_id), _runs(conn, session_id)
    ch = challenges.get(s["challenge_id"])
    if not text.strip():
        return {"est_tokens": 0, "est_context_tokens": 0, "hints": [], "blocked": False}
    features, built, hints = _prompt_context(s, prompts, runs, ch, text, code)
    return {
        "est_tokens": features["est_tokens"],
        "est_context_tokens": built["est_input_tokens"],
        "baseline_tokens": built["baseline_input_tokens"],
        "parts": built["parts"],
        "hints": hints,
        "blocked": any(h["severity"] == "block" for h in hints),
    }


def send_prompt(session_id: str, text: str, code: str, *, provider_override: str | None = None) -> dict[str, Any]:
    """One AI turn: analyse, enforce budget/cap, build the reduced context, call the provider, account tokens."""
    expire_if_due(session_id)
    autosave(session_id, code)
    with db.connect() as conn:
        s = _session(conn, session_id)
        prompts, runs = _prompts(conn, session_id), _runs(conn, session_id)
    _require_active(s)
    ch = challenges.get(s["challenge_id"])
    m = meter(s, prompts, ch)
    if m["locked"]:
        raise ServiceError("Token budget exhausted. The assistant is locked for this session.", 409)

    features, built, hints = _prompt_context(s, prompts, runs, ch, text, code)
    if any(h["severity"] == "block" for h in hints):
        raise ServiceError(next(h["message"] for h in hints if h["severity"] == "block"), 422)

    last_run = runs[-1] if runs else None
    failing = [r["name"] for r in (last_run["results"] if last_run else [])
               if not r["passed"] and r["kind"] in _visible_kinds(s["phase"])]
    request = ProviderRequest(
        system_blocks=built["system_blocks"], messages=built["messages"],
        est_input_tokens=built["est_input_tokens"], cacheable_tokens=built["cacheable_tokens"],
        is_first_call=not prompts, challenge=ch, lang=s["lang"], phase=s["phase"],
        conversation_text="\n".join([p["text"] for p in prompts] + [text]), prompt=text, current_code=code,
        injected_bug=s["injected_bug"], failing_tests=failing,
    )
    try:
        result = get_provider(provider_override).generate(request)
    except ProviderError as exc:
        raise ServiceError(str(exc), 502) from exc

    charged = result["input_tokens"] + result["output_tokens"] + math.ceil(CACHED_TOKEN_WEIGHT * result["cached_tokens"])
    baseline = built["baseline_input_tokens"] + analysis.estimate_tokens(result["text"])
    est_actual = (built["est_input_tokens"] - (0 if request["is_first_call"] else built["cacheable_tokens"])
                  + math.ceil(CACHED_TOKEN_WEIGHT * (0 if request["is_first_call"] else built["cacheable_tokens"]))
                  + analysis.estimate_tokens(result["text"]))
    saved = max(0, baseline - est_actual)
    seq = (prompts[-1]["seq"] if prompts else 0) + 1
    t = now()

    with db.write_lock, db.connect() as conn:
        conn.execute(
            """INSERT INTO prompts (session_id, seq, phase, text, reply, code, tokens_in, tokens_cached, tokens_out,
                   total_tokens, baseline_tokens, saved_tokens, provider, model, latency_ms, features, hints,
                   context_parts, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (session_id, seq, s["phase"], text, result["text"], result["code"], result["input_tokens"],
             result["cached_tokens"], result["output_tokens"], charged, baseline, saved, result["provider"],
             result["model"], result["latency_ms"], db.dumps(features), db.dumps(hints), db.dumps(built["parts"]), t),
        )
        new_used = s["tokens_used"] + charged
        conn.execute(
            "UPDATE sessions SET tokens_used = ?, ai_seen_code = ?, ai_locked = ? WHERE id = ?",
            (new_used, result["code"] or code, int(new_used >= ch["token_budget"]), session_id),
        )
    log.info("prompt_sent", extra={"session_id": session_id, "seq": seq, "tokens": charged, "saved": saved})
    state = candidate_state(session_id)
    return {"prompt": state["prompts"][-1], "meter": state["meter"], "hints": hints}


def apply_code(session_id: str, prompt_seq: int) -> dict[str, Any]:
    with db.write_lock, db.connect() as conn:
        s = _session(conn, session_id)
        _require_active(s)
        row = conn.execute("SELECT code FROM prompts WHERE session_id = ? AND seq = ?", (session_id, prompt_seq)).fetchone()
        if row is None or not row["code"]:
            raise ServiceError("That reply has no code to apply", 404)
        conn.execute("UPDATE prompts SET applied = 1 WHERE session_id = ? AND seq = ?", (session_id, prompt_seq))
        conn.execute("UPDATE sessions SET code = ?, ai_seen_code = ? WHERE id = ?", (row["code"], row["code"], session_id))
        conn.execute("INSERT INTO snapshots (session_id, source, code, created_at) VALUES (?,?,?,?)",
                     (session_id, "ai", row["code"], now()))
    return {"code": row["code"]}


def _record_run(session_id: str, s: dict[str, Any], kind: str, tests: list[dict[str, Any]], code: str,
                phase: str | None = None) -> dict[str, Any]:
    ch = challenges.get(s["challenge_id"])
    phase = phase or s["phase"]
    outcome = executor.run_tests(code, s["lang"], ch["entrypoint"][s["lang"]], tests)
    res = outcome["results"]
    regression = [r for r in res if r["kind"] in {"public", "hidden"}]
    reg_rate = (sum(r["weight"] for r in regression if r["passed"]) / sum(r["weight"] for r in regression)) if regression else None
    with db.write_lock, db.connect() as conn:
        last_seq = conn.execute("SELECT COALESCE(MAX(seq), 0) AS m FROM prompts WHERE session_id = ?", (session_id,)).fetchone()["m"]
        cur = conn.execute(
            """INSERT INTO runs (session_id, phase, kind, code, results, public_rate, hidden_rate, debug_rate,
                   regression_rate, error, after_prompt_seq, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            (session_id, phase, kind, code, db.dumps(res), executor.weighted_rate(res, "public"),
             executor.weighted_rate(res, "hidden"), executor.weighted_rate(res, "debug"),
             reg_rate if phase == "debug" else None, outcome["fatal"], last_seq, now()),
        )
        run_id = cur.lastrowid
    with db.connect() as conn:
        return next(r for r in _runs(conn, session_id) if r["id"] == run_id)


def run_public(session_id: str, code: str) -> dict[str, Any]:
    """Candidate-initiated run: public tests (plus debug tests once the bug is injected)."""
    expire_if_due(session_id)
    autosave(session_id, code)
    with db.connect() as conn:
        s = _session(conn, session_id)
    _require_active(s)
    ch = challenges.get(s["challenge_id"])
    tests = [t for t in ch["tests"] if t["kind"] in _visible_kinds(s["phase"])]
    run = _record_run(session_id, s, "run", tests, code)
    return {"run": _candidate_run(run, s["phase"])}


def submit(session_id: str, code: str) -> dict[str, Any]:
    """Solve phase: public + hidden; on all-public-green, inject the bug. Debug phase: full suite + debug tests."""
    expire_if_due(session_id)
    autosave(session_id, code)
    with db.connect() as conn:
        s = _session(conn, session_id)
    _require_active(s)
    ch = challenges.get(s["challenge_id"])

    if s["phase"] == "solve":
        tests = [t for t in ch["tests"] if t["kind"] in {"public", "hidden"}]
        run = _record_run(session_id, s, "submit", tests, code)
        if run["public_rate"] != 1.0:
            return {"run": _candidate_run(run, "solve"), "injected": False,
                    "message": "Not all public tests pass yet. Fix them before the debug phase can start."}
        bug = injector.inject(ch, s["lang"], code, seed=f"{s['id']}:{ch['id']}")
        if bug is None:
            with db.write_lock, db.connect() as conn:
                conn.execute("UPDATE sessions SET phase = 'done' WHERE id = ?", (session_id,))
            return {"run": _candidate_run(run, "solve"), "injected": False,
                    "message": "All public tests pass. This challenge has no debug phase. Finish when ready."}
        with db.write_lock, db.connect() as conn:
            conn.execute(
                "UPDATE sessions SET phase = 'debug', pre_bug_code = ?, injected_bug = ?, code = ?, ai_seen_code = ? WHERE id = ?",
                (code, db.dumps(bug), bug["mutated_code"], bug["mutated_code"], session_id),
            )
            conn.execute("INSERT INTO snapshots (session_id, source, code, created_at) VALUES (?,?,?,?)",
                         (session_id, "inject", bug["mutated_code"], now()))
        # Baseline debug run on the mutated code: the candidate sees exactly what broke,
        # and later prompts are scored as revisions against it.
        with db.connect() as conn:
            s = _session(conn, session_id)
        _record_run(session_id, s, "inject", [t for t in ch["tests"] if t["kind"] in {"public", "debug"}],
                    bug["mutated_code"], phase="debug")
        log.info("bug_injected", extra={"session_id": session_id, "bug": bug["id"], "method": bug["method"]})
        return {"run": _candidate_run(run, "solve"), "injected": True, "code": bug["mutated_code"],
                "message": "Submission recorded. A regression has now been introduced into your code: find it, fix it and resubmit."}

    tests = list(ch["tests"])
    run = _record_run(session_id, s, "submit", tests, code)
    fixed = run["debug_rate"] == 1.0 and (run["regression_rate"] or 0) == 1.0
    return {"run": _candidate_run(run, "debug"), "injected": False, "fixed": fixed,
            "message": "Regression fixed and the full suite passes. Finish when ready." if fixed
            else "Some tests still fail. Keep debugging, or finish to be scored as-is."}


def finish(session_id: str, reason: str = "candidate") -> ScoreCard:
    """Close the session, run a final evaluation of the current code, and score it."""
    with db.connect() as conn:
        s = _session(conn, session_id)
    if s["status"] == "completed" and s["score"]:
        return s["score"]  # type: ignore[no-any-return]
    ch = challenges.get(s["challenge_id"])
    with db.connect() as conn:
        runs = _runs(conn, session_id)
    if s["phase"] == "solve" and not any(r["kind"] == "submit" and r["public_rate"] == 1.0 for r in runs):
        _record_run(session_id, s, "final", [t for t in ch["tests"] if t["kind"] in {"public", "hidden"}], s["code"])
    elif s["phase"] == "debug":
        _record_run(session_id, s, "final", list(ch["tests"]), s["code"])
    with db.write_lock, db.connect() as conn:
        conn.execute("UPDATE sessions SET status = 'completed', phase = 'done', finished_at = ? WHERE id = ?",
                     (min(now(), s["ends_at"]) if reason == "timeout" else now(), session_id))
    card = rescore(session_id)
    log.info("session_finished", extra={"session_id": session_id, "reason": reason, "total": card["total"]})
    return card


def rescore(session_id: str) -> ScoreCard:
    with db.connect() as conn:
        s = _session(conn, session_id)
        prompts, runs, integ = _prompts(conn, session_id), _runs(conn, session_id), _integrity(conn, session_id)
    card = scoring.compute_score(challenge=challenges.get(s["challenge_id"]), session=s, prompts=prompts,
                                 runs=runs, integrity=integ)
    with db.write_lock, db.connect() as conn:
        conn.execute("UPDATE sessions SET score = ? WHERE id = ?", (db.dumps(card), session_id))
    return card


def log_integrity(session_id: str, type_: str, detail: str) -> None:
    with db.write_lock, db.connect() as conn:
        s = _session(conn, session_id)
        if s["status"] != "active":
            return
        conn.execute("INSERT INTO integrity (session_id, type, detail, created_at) VALUES (?,?,?,?)",
                     (session_id, type_, detail, now()))


# --------------------------------------------------------------------------- evaluator

def _summary_row(s: dict[str, Any], prompts: list[dict[str, Any]], integ: list[dict[str, Any]]) -> dict[str, Any]:
    card = s["score"]
    comp = {c["key"]: c["score"] for c in card["components"]} if card else {}
    total = s["override"]["total"] if s["override"] else (card["total"] if card else None)
    return {
        "id": s["id"], "candidate_name": s["candidate_name"], "persona": s["persona"], "synthetic": bool(s["synthetic"]),
        "lang": s["lang"], "status": s["status"], "phase": s["phase"],
        "total": total, "computed_total": card["total"] if card else None, "overridden": bool(s["override"]),
        "prompt_quality": comp.get("prompt_quality"), "prompt_improvement": comp.get("prompt_improvement"),
        "test_cases": comp.get("test_cases"), "debug": comp.get("debug"),
        "tokens_used": s["tokens_used"], "prompts": len(prompts),
        "saved_tokens": sum(p["saved_tokens"] for p in prompts),
        "baseline_tokens": sum(p["baseline_tokens"] for p in prompts),
        "duration_s": int((s["finished_at"] or now()) - s["started_at"]),
        "integrity_events": len([e for e in integ if e["type"] != "focus_return"]),
        "bug_injected": bool(s["injected_bug"]),
    }


def list_for_challenge(challenge_id: str) -> list[dict[str, Any]]:
    with db.connect() as conn:
        ids = [r["id"] for r in conn.execute(
            "SELECT id FROM sessions WHERE challenge_id = ? ORDER BY started_at", (challenge_id,)).fetchall()]
        rows = []
        for sid in ids:
            s = _session(conn, sid)
            rows.append(_summary_row(s, _prompts(conn, sid), _integrity(conn, sid)))
    rows.sort(key=lambda r: (r["total"] is None, -(r["total"] or 0)))
    return rows


def evaluator_detail(session_id: str) -> dict[str, Any]:
    with db.connect() as conn:
        s = _session(conn, session_id)
        prompts, runs, integ = _prompts(conn, session_id), _runs(conn, session_id), _integrity(conn, session_id)
        snaps = [dict(r) for r in conn.execute(
            "SELECT id, source, code, created_at FROM snapshots WHERE session_id = ? ORDER BY id", (session_id,)).fetchall()]
    ch = challenges.get(s["challenge_id"])
    budget = ch["token_budget"]
    return {
        "summary": _summary_row(s, prompts, integ),
        "challenge": {"id": ch["id"], "title": ch["title"], "token_budget": budget, "ref_solve_tokens": ch["ref_solve_tokens"]},
        "score": s["score"], "override": s["override"],
        "injected_bug": None if not s["injected_bug"] else {
            k: s["injected_bug"][k] for k in ("id", "description", "method", "broken_tests", "mutated_code")
        },
        "pre_bug_code": s["pre_bug_code"], "final_code": s["code"],
        "prompts": [{**_prompt_view(p), "features": p["features"]} for p in prompts],
        "runs": runs, "integrity": integ, "snapshots": snaps,
        "meter": meter(s, prompts, ch),
    }


def override(session_id: str, total: float, note: str) -> dict[str, Any]:
    with db.write_lock, db.connect() as conn:
        s = _session(conn, session_id)
        if s["status"] != "completed":
            raise ServiceError("Only completed sessions can be overridden", 409)
        value = {"total": round(total, 1), "note": note.strip(), "at": now(), "previous": s["score"]["total"] if s["score"] else None}
        conn.execute("UPDATE sessions SET override = ? WHERE id = ?", (db.dumps(value), session_id))
        conn.execute("INSERT INTO integrity (session_id, type, detail, created_at) VALUES (?,?,?,?)",
                     (session_id, "evaluator_override", f"{value['previous']} -> {value['total']}: {value['note']}"[:300], now()))
    return value
