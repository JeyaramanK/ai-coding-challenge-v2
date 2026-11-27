"""Five synthetic candidates, replayed through the real pipeline.

Each persona is a script of actions run against the service layer with the
deterministic mock assistant and a fake clock - real sandbox executions, real
bug injection, real scoring. Only the human is simulated.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from .. import db
from ..clock import FakeClock, now, use_clock
from . import challenges, sessions

log = logging.getLogger(__name__)

Action = tuple[str, Any]


def _statement(ch: dict[str, Any]) -> str:
    return str(ch["statement_md"])


def _efficient(ch: dict[str, Any]) -> list[Action]:
    return [
        ("wait", 75),
        ("prompt", "Implement merge_intervals(intervals) returning a list of [start, end]. Sort by start first because the "
                   "input can be unsorted. Treat touching intervals as overlapping (use <=, so [1,4],[4,5] -> [1,5]). "
                   "Return [] for empty input."),
        ("apply", None), ("wait", 40), ("run", None), ("wait", 30), ("submit", None),
        ("wait", 60), ("run", None), ("wait", 70),
        ("prompt", "After the regression, debug_touching_pair / debug_nested_long fail. The merge loop changed: check the "
                   "boundary comparison (<=) and the max() when extending. Restore only that line."),
        ("apply", None), ("wait", 25), ("submit", None), ("wait", 20), ("finish", None),
    ]


def _over_prompter(ch: dict[str, Any]) -> list[Action]:
    return [
        ("wait", 30), ("prompt", "write the code"), ("wait", 20),
        ("prompt", "merge intervals please"), ("apply", None), ("wait", 20), ("run", None), ("wait", 45),
        ("prompt", "It doesn't work. Here is the problem again:\n\n" + _statement(ch) + "\n\nand here is my code:\n```\n{code}\n```\nfix it"),
        ("apply", None), ("integrity", ("tab_blur", "left the tab for 48s")), ("wait", 90), ("run", None), ("wait", 40),
        ("prompt", "still wrong, the touching_intervals test fails. Here is the full code again:\n```\n{code}\n```\n"
                   "give me the full code, the complete solution please"),
        ("apply", None), ("wait", 30), ("run", None), ("wait", 20), ("submit", None), ("wait", 60),
        ("prompt", "fix it"), ("wait", 30),
        ("prompt", "there is a bug now and the tests fail after your change. rewrite everything, full code:\n```\n{code}\n```"),
        ("apply", None), ("integrity", ("tab_blur", "left the tab for 31s")), ("wait", 50), ("submit", None), ("wait", 15), ("finish", None),
    ]


def _manual_coder(ch: dict[str, Any]) -> list[Action]:
    fixed = (
        "def merge_intervals(intervals):\n    if not intervals:\n        return []\n"
        "    intervals = sorted(intervals, key=lambda iv: iv[0])\n    merged = [list(intervals[0])]\n"
        "    for start, end in intervals[1:]:\n        if start <= merged[-1][1]:\n"
        "            merged[-1][1] = max(merged[-1][1], end)\n        else:\n            merged.append([start, end])\n"
        "    return merged\n"
    )
    return [
        ("wait", 60),
        ("prompt", "Give me a function skeleton for merge_intervals that sorts the input by start."),
        ("apply", None), ("wait", 240), ("edit", fixed), ("wait", 30), ("run", None), ("wait", 20), ("submit", None),
        ("wait", 200), ("restore_pre_bug", None), ("wait", 20), ("run", None), ("wait", 15), ("submit", None), ("finish", None),
    ]


def _struggling_debugger(ch: dict[str, Any]) -> list[Action]:
    return [
        ("wait", 50),
        ("prompt", "Write merge_intervals that sorts the intervals by start and merges overlapping or touching intervals "
                   "(shared endpoints merge), returning the merged list."),
        ("apply", None), ("wait", 30), ("run", None), ("wait", 20), ("submit", None), ("wait", 90),
        ("prompt", "fix it"), ("integrity", ("tab_blur", "left the tab for 120s")), ("wait", 120),
        ("prompt", "it's not working"), ("wait", 60), ("prompt", "help"),
        ("integrity", ("paste_external", "pasted 412 characters not produced by the assistant")),
        ("integrity", ("tab_blur", "left the tab for 75s")), ("wait", 200),
        ("edit_append", "\n# tried something\n"), ("submit", None), ("wait", 300), ("finish", None),
    ]


def _budget_burner(ch: dict[str, Any]) -> list[Action]:
    long_prompt = ("Please write the merge intervals code again and make it better. Here is the full problem so you "
                   "have everything:\n\n" + _statement(ch) + "\n\nCurrent code:\n```\n{code}\n```\n"
                   "Give me the complete code with comments and explain every line in detail.")
    actions: list[Action] = [("wait", 20)]
    for i in range(40):
        actions += [("prompt", long_prompt), ("apply", None), ("wait", 12)]
        if i % 6 == 5:
            actions += [("run", None)]
    actions += [("submit", None), ("finish", None)]
    return actions


PERSONAS: list[tuple[str, str, Callable[[dict[str, Any]], list[Action]]]] = [
    ("Aarav Mehta", "Efficient Expert", _efficient),
    ("Sofia Rossi", "Over-Prompter", _over_prompter),
    ("Daniel Kim", "Manual Coder", _manual_coder),
    ("Lena Fischer", "Struggling Debugger", _struggling_debugger),
    ("Omar Haddad", "Budget Burner", _budget_burner),
]


def _code(sid: str) -> str:
    with db.connect() as conn:
        return str(conn.execute("SELECT code FROM sessions WHERE id = ?", (sid,)).fetchone()["code"])


def _run_script(sid: str, actions: list[Action], clock: FakeClock) -> None:
    for kind, arg in actions:
        if kind == "wait":
            clock.advance(float(arg))
            continue
        clock.advance(4)
        try:
            if kind == "prompt":
                sessions.send_prompt(sid, str(arg).replace("{code}", _code(sid)), _code(sid), provider_override="mock")
            elif kind == "apply":
                with db.connect() as conn:
                    row = conn.execute("SELECT seq, code FROM prompts WHERE session_id = ? ORDER BY seq DESC LIMIT 1",
                                       (sid,)).fetchone()
                if row and row["code"]:
                    sessions.apply_code(sid, int(row["seq"]))
            elif kind == "run":
                sessions.run_public(sid, _code(sid))
            elif kind == "submit":
                sessions.submit(sid, _code(sid))
            elif kind == "edit":
                sessions.autosave(sid, str(arg))
            elif kind == "edit_append":
                sessions.autosave(sid, _code(sid) + str(arg))
            elif kind == "restore_pre_bug":
                with db.connect() as conn:
                    pre = conn.execute("SELECT pre_bug_code FROM sessions WHERE id = ?", (sid,)).fetchone()["pre_bug_code"]
                if pre:
                    sessions.autosave(sid, pre)
            elif kind == "integrity":
                sessions.log_integrity(sid, arg[0], arg[1])
            elif kind == "finish":
                sessions.finish(sid)
        except sessions.ServiceError as exc:
            # Scripts deliberately hit limits (e.g. the budget burner); that is the point.
            log.info("synthetic_action_rejected", extra={"session_id": sid, "action": kind, "reason": exc.message})


def clear_synthetic(challenge_id: str) -> None:
    with db.write_lock, db.connect() as conn:
        ids = [r["id"] for r in conn.execute(
            "SELECT id FROM sessions WHERE challenge_id = ? AND synthetic = 1", (challenge_id,)).fetchall()]
        for table in ("prompts", "runs", "snapshots", "integrity"):
            conn.executemany(f"DELETE FROM {table} WHERE session_id = ?", [(i,) for i in ids])  # noqa: S608 - fixed table names
        conn.executemany("DELETE FROM sessions WHERE id = ?", [(i,) for i in ids])


def generate(challenge_id: str = challenges.SEED_ID) -> list[dict[str, Any]]:
    """(Re)create the five synthetic candidates for a challenge and return their summary rows."""
    ch = challenges.get(challenge_id)
    clear_synthetic(challenge_id)
    base = now() - 2 * 86400
    for i, (name, persona, script) in enumerate(PERSONAS):
        clock = FakeClock(base + i * 3600)
        with use_clock(clock):
            lang = "python"
            joined = sessions.join(ch["invite_code"], name, lang, synthetic=True, persona=persona)
            _run_script(joined["session_id"], script(ch), clock)
            sessions.finish(joined["session_id"])
    return [r for r in sessions.list_for_challenge(challenge_id) if r["synthetic"]]


def ensure_synthetic(challenge_id: str = challenges.SEED_ID) -> None:
    with db.connect() as conn:
        n = conn.execute("SELECT COUNT(*) AS n FROM sessions WHERE challenge_id = ? AND synthetic = 1",
                         (challenge_id,)).fetchone()["n"]
    if n == 0:
        generate(challenge_id)
