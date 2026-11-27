"""Controlled, reproducible bug injection.

Selection is deterministic: the candidate's session id and the challenge id hash to
a bug index (or ``PF_PIN_BUG`` pins one for a rehearsed demo). A mutation is only
accepted once the test runner proves it breaks at least one debug test.
"""

from __future__ import annotations

import hashlib
import re
from typing import Any, TypedDict

from ..config import settings
from .executor import run_tests


class InjectedBug(TypedDict):
    id: str
    description: str
    keywords: list[str]
    method: str               # "mutation" | "fallback"
    original_code: str
    mutated_code: str
    broken_tests: list[str]


def _ordered_candidates(bugs: list[dict[str, Any]], seed: str) -> list[dict[str, Any]]:
    if not bugs:
        return []
    if settings.pin_bug.isdigit():
        start = int(settings.pin_bug) % len(bugs)
    else:
        start = int(hashlib.sha256(seed.encode()).hexdigest(), 16) % len(bugs)
    return bugs[start:] + bugs[:start]


def inject(challenge: dict[str, Any], lang: str, code: str, seed: str) -> InjectedBug | None:
    """Apply the first catalogue bug (in deterministic order) that provably breaks a debug test."""
    bugs = [b for b in challenge.get("bugs", []) if b["lang"] == lang]
    debug_tests = [t for t in challenge["tests"] if t["kind"] == "debug"]
    if not debug_tests:
        return None
    entry = challenge["entrypoint"][lang]

    attempts: list[tuple[dict[str, Any], str, str]] = []
    for bug in _ordered_candidates(bugs, seed):
        mutated, count = re.subn(bug["find"], bug["replace"], code, count=1)
        if count:
            attempts.append((bug, mutated, "mutation"))
    # Fallbacks only if no pattern matched the candidate's own code.
    if not attempts:
        attempts = [(b, b["fallback_code"], "fallback") for b in _ordered_candidates(bugs, seed) if b.get("fallback_code")]

    already_failing = {r["name"] for r in run_tests(code, lang, entry, debug_tests)["results"] if not r["passed"]}
    for bug, mutated, method in attempts:
        outcome = run_tests(mutated, lang, entry, debug_tests)
        # Only count tests this mutation newly breaks, not ones that already failed.
        broken = [r["name"] for r in outcome["results"] if not r["passed"] and r["name"] not in already_failing]
        if broken:
            return InjectedBug(
                id=bug["id"],
                description=bug["description"],
                keywords=list(bug.get("keywords", [])),
                method=method,
                original_code=code,
                mutated_code=mutated,
                broken_tests=broken,
            )
    return None
