"""Explainable scoring: Prompt Quality 40 · Prompt Improvement 10 · Test Cases 30 · Debug 20.

Deterministic by construction - the same session always produces the same score.
Every sub-score carries a plain-language reason and evidence ids (``prompt:N``,
``run:N``) the UI links to.
"""

from __future__ import annotations

import time
from collections import Counter
from typing import Any

from ..types import Component, ScoreCard, SubScore


def _clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


def _r(x: float) -> float:
    return round(x, 1)


def _length_band(words: int) -> float:
    if words < 5:
        return 0.0
    if words < 8:
        return 0.5
    if words <= 150:
        return 1.0
    return 0.6


def prompt_clarity(f: dict[str, Any]) -> float:
    score = 0.35 * f["has_goal"] + 0.25 * f["has_io_terms"] + 0.2 * f["has_examples"] + 0.2 * _length_band(f["words"])
    return min(score, 0.2) if f["vague"] else score


def prompt_constraints(f: dict[str, Any]) -> float:
    ref = 0.4 if f["mentions_tests"] else 0.2 if f["mentions_failure_terms"] else 0.0
    return _clamp(0.3 * len(f["constraint_hits"]) + ref - 0.5 * f["redundancy"])


def _run_before(runs: list[dict[str, Any]], seq: int) -> dict[str, Any] | None:
    before = [r for r in runs if r["after_prompt_seq"] < seq]
    return before[-1] if before else None


def _run_after(runs: list[dict[str, Any]], seq: int) -> dict[str, Any] | None:
    for r in runs:
        if r["after_prompt_seq"] >= seq:
            return r
    return None


def _phase_rate(run: dict[str, Any] | None, phase: str) -> float | None:
    if run is None:
        return None
    return run["debug_rate"] if phase == "debug" else run["public_rate"]


def _norm_code(code: str | None) -> str:
    return "\n".join(ln.rstrip() for ln in (code or "").strip().splitlines())


def _led_to_green(p: dict[str, Any], runs: list[dict[str, Any]]) -> bool:
    """True only when the assistant's own code (unmodified) produced the next green run."""
    nxt = _run_after(runs, p["seq"])
    if nxt is None or _phase_rate(nxt, p["phase"]) != 1.0 or not p.get("code"):
        return False
    return _norm_code(nxt.get("code")) == _norm_code(p["code"])


def score_prompt_quality(prompts: list[dict[str, Any]], runs: list[dict[str, Any]], challenge: dict[str, Any], tokens_used: int) -> Component:
    if not prompts:
        subs = [SubScore(name=n, score=0, max=10, reason="No prompts were sent to the assistant.", evidence=[])
                for n in ("Clarity & specificity", "Constraints & context use", "Token efficiency", "Effectiveness")]
        return Component(key="prompt_quality", name="Prompt Quality", score=0, max=40, subs=subs)

    weights = [1.5 if _led_to_green(p, runs) else 1.0 for p in prompts]
    wsum = sum(weights)
    clar = [prompt_clarity(p["features"]) for p in prompts]
    cons = [prompt_constraints(p["features"]) for p in prompts]
    clar_avg = sum(c * w for c, w in zip(clar, weights, strict=False)) / wsum
    cons_avg = sum(c * w for c, w in zip(cons, weights, strict=False)) / wsum

    worst_c = min(range(len(prompts)), key=lambda i: clar[i])
    best_c = max(range(len(prompts)), key=lambda i: clar[i])
    vague_n = sum(1 for p in prompts if p["features"]["vague"])
    clarity_reason = (
        f"Average clarity {clar_avg:.0%} over {len(prompts)} prompts (goal, I/O terms, examples, length). "
        f"{vague_n} vague prompt(s). Strongest: prompt {prompts[best_c]['seq']}; weakest: prompt {prompts[worst_c]['seq']}. "
        "Prompts that led to a passing run count 1.5x."
    )

    pasted_n = sum(1 for p in prompts if p["features"]["pasted_code"])
    restated_n = sum(1 for p in prompts if p["features"]["restated_statement"])
    ref_n = sum(1 for p in prompts if p["features"]["mentions_tests"])
    cons_reason = (
        f"Average {cons_avg:.0%}: {ref_n} prompt(s) referenced specific tests; "
        f"{pasted_n} re-pasted code the assistant already had; {restated_n} restated the statement."
    )
    cons_evidence = [f"prompt:{p['seq']}" for p in prompts if p["features"]["pasted_code"] or p["features"]["restated_statement"]][:4]

    ref, budget = challenge["ref_solve_tokens"], challenge["token_budget"]
    eff = 1.0 if tokens_used <= ref else _clamp(1 - (tokens_used - ref) / (budget - ref))
    avg_red = sum(p["features"]["redundancy"] for p in prompts) / len(prompts)
    eff_score = _clamp(eff - 0.5 * avg_red)
    eff_reason = (
        f"Used {tokens_used:,} tokens against a {ref:,}-token reference solve and a {budget:,} budget "
        f"(efficiency {eff:.0%}); average redundancy {avg_red:.0%} costs {0.5 * avg_red:.0%}."
    )

    solve_prompts = [p for p in prompts if p["phase"] == "solve"]
    first_green = next((i for i, p in enumerate(solve_prompts, 1) if _led_to_green(p, runs)), None)
    if first_green is None:
        green_any = any(r["public_rate"] == 1.0 for r in runs if r["phase"] == "solve")
        effectiveness = 0.2 if green_any else 0.0
        eff_r = ("Public tests went green only after manual edits." if green_any
                 else "The assistant's code never passed the public tests.")
        eff_ev: list[str] = []
    else:
        effectiveness = 1.0 if first_green <= 2 else _clamp(1.0 - (first_green - 2) * (0.8 / 6), 0.2)
        eff_r = f"First green run came after prompt {first_green} (full marks at 2 or fewer, 20% at 8 or more)."
        eff_ev = [f"prompt:{solve_prompts[first_green - 1]['seq']}"]

    subs = [
        SubScore(name="Clarity & specificity", score=_r(10 * clar_avg), max=10, reason=clarity_reason,
                 evidence=[f"prompt:{prompts[best_c]['seq']}", f"prompt:{prompts[worst_c]['seq']}"]),
        SubScore(name="Constraints & context use", score=_r(10 * cons_avg), max=10, reason=cons_reason, evidence=cons_evidence),
        SubScore(name="Token efficiency", score=_r(10 * eff_score), max=10, reason=eff_reason, evidence=[]),
        SubScore(name="Effectiveness", score=_r(10 * effectiveness), max=10, reason=eff_r, evidence=eff_ev),
    ]
    return Component(key="prompt_quality", name="Prompt Quality", score=_r(sum(s["score"] for s in subs)), max=40, subs=subs)


def score_prompt_improvement(prompts: list[dict[str, Any]], runs: list[dict[str, Any]]) -> Component:
    revisions = []
    for p in prompts:
        before = _run_before(runs, p["seq"])
        rate = _phase_rate(before, p["phase"])
        if before is not None and before["phase"] == p["phase"] and rate is not None and rate < 1.0:
            revisions.append((p, before))

    if not revisions:
        green = any(_led_to_green(p, runs) for p in prompts)
        if green:
            subs = [
                SubScore(name="Feedback incorporation", score=5, max=5, reason="No revision was needed: the first attempt passed.", evidence=[]),
                SubScore(name="Pass-rate gain", score=3, max=3, reason="No revision was needed.", evidence=[]),
                SubScore(name="Convergence", score=2, max=2, reason="No revision was needed.", evidence=[]),
            ]
        else:
            reason = "No prompt revisions followed a failing test run."
            subs = [SubScore(name=n, score=0, max=m, reason=reason, evidence=[])
                    for n, m in (("Feedback incorporation", 5), ("Pass-rate gain", 3), ("Convergence", 2))]
        return Component(key="prompt_improvement", name="Prompt Improvement", score=_r(sum(s["score"] for s in subs)), max=10, subs=subs)

    inc_vals, gains = [], []
    for p, before in revisions:
        f = p["features"]
        inc_vals.append(1.0 if f["mentions_tests"] else 0.5 if f["mentions_failure_terms"] else 0.0)
        after = _run_after(runs, p["seq"])
        b, a = _phase_rate(before, p["phase"]), _phase_rate(after, p["phase"])
        gains.append((a - b) if (a is not None and b is not None) else 0.0)
    inc = sum(inc_vals) / len(inc_vals)
    avg_gain = sum(gains) / len(gains)
    gain_pts = 3 * _clamp(avg_gain * 3)

    first_tokens = prompts[0]["features"]["est_tokens"]
    last_tokens = revisions[-1][0]["features"]["est_tokens"]
    rev_red = sum(p["features"]["redundancy"] for p, _ in revisions) / len(revisions)
    compact = last_tokens <= 1.5 * max(first_tokens, 20)
    lean = rev_red <= min(0.3, prompts[0]["features"]["redundancy"] + 0.1)
    conv = (1.0 if compact else 0.0) + (1.0 if lean else 0.0)

    ev = [f"prompt:{p['seq']}" for p, _ in revisions][:4]
    subs = [
        SubScore(name="Feedback incorporation", score=_r(5 * inc), max=5,
                 reason=f"{sum(1 for v in inc_vals if v == 1.0)} of {len(revisions)} revision(s) named the failing test; "
                        f"{sum(1 for v in inc_vals if v == 0.5)} mentioned the failure in general terms.", evidence=ev),
        SubScore(name="Pass-rate gain", score=_r(gain_pts), max=3,
                 reason=f"Average pass-rate change per revision: {avg_gain:+.0%}.", evidence=ev),
        SubScore(name="Convergence", score=_r(conv), max=2,
                 reason=f"Revision prompts {'stayed' if compact else 'did not stay'} compact (last {last_tokens} vs first {first_tokens} tokens) "
                        f"and {'stayed lean' if lean else 'repeated context'} (redundancy {rev_red:.0%}).", evidence=[]),
    ]
    return Component(key="prompt_improvement", name="Prompt Improvement", score=_r(sum(s["score"] for s in subs)), max=10, subs=subs)


def score_tests(runs: list[dict[str, Any]]) -> Component:
    solve_submits = [r for r in runs if r["phase"] == "solve" and r["kind"] in {"submit", "final"} and r["hidden_rate"] is not None]
    passing = [r for r in solve_submits if r["public_rate"] == 1.0]
    run = passing[0] if passing else (solve_submits[-1] if solve_submits else None)
    if run is None:
        subs = [SubScore(name="Public tests", score=0, max=10, reason="No submission was evaluated.", evidence=[]),
                SubScore(name="Hidden tests", score=0, max=20, reason="No submission was evaluated.", evidence=[])]
    else:
        def count(kind: str) -> str:
            rs = [x for x in run["results"] if x["kind"] == kind]
            return f"{sum(x['passed'] for x in rs)}/{len(rs)}"
        subs = [
            SubScore(name="Public tests", score=_r(10 * (run["public_rate"] or 0)), max=10,
                     reason=f"{count('public')} public tests passed on the scored submission.", evidence=[f"run:{run['id']}"]),
            SubScore(name="Hidden tests", score=_r(20 * (run["hidden_rate"] or 0)), max=20,
                     reason=f"{count('hidden')} hidden tests passed (edge cases the candidate never saw).",
                     evidence=[f"run:{run['id']}"]),
        ]
    return Component(key="test_cases", name="Test Cases", score=_r(sum(s["score"] for s in subs)), max=30, subs=subs)


def score_debug(session: dict[str, Any], runs: list[dict[str, Any]], prompts: list[dict[str, Any]], budget: int) -> Component:
    if not session.get("injected_bug"):
        reason = "Debug phase not reached: public tests never all passed on submission."
        subs = [SubScore(name=n, score=0, max=m, reason=reason, evidence=[])
                for n, m in (("Debug tests", 12), ("Regression tests", 5), ("Debug efficiency", 3))]
        return Component(key="debug", name="Debug Test Cases", score=0, max=20, subs=subs)

    debug_runs = [r for r in runs if r["phase"] == "debug" and r["kind"] in {"submit", "final"}]
    final = debug_runs[-1] if debug_runs else None
    d_rate = (final["debug_rate"] or 0) if final else 0
    reg_rate = (final["regression_rate"] or 0) if final else 0
    failed_submits = 0
    for r in debug_runs:
        if r["kind"] == "submit" and r["debug_rate"] == 1.0:
            break
        if r["kind"] == "submit":
            failed_submits += 1
    debug_tokens = sum(p["total_tokens"] for p in prompts if p["phase"] == "debug")
    if d_rate < 1.0:
        eff, eff_reason = 0.0, "The regression was not fixed."
    else:
        eff = max(0.0, 3 - failed_submits - (1 if debug_tokens > 0.3 * budget else 0))
        eff_reason = (f"Fixed with {failed_submits} failed resubmission(s) and {debug_tokens:,} debug-phase tokens "
                      f"({debug_tokens / budget:.0%} of budget; penalty above 30%).")
    bug = session["injected_bug"]
    ev = [f"run:{final['id']}"] if final else []
    subs = [
        SubScore(name="Debug tests", score=_r(12 * d_rate), max=12,
                 reason=f"Injected bug: {bug['description']} Debug-test pass rate after the fix: {d_rate:.0%}.", evidence=ev),
        SubScore(name="Regression tests", score=_r(5 * reg_rate), max=5,
                 reason=f"Original public and hidden suite after the fix: {reg_rate:.0%} passing.", evidence=ev),
        SubScore(name="Debug efficiency", score=_r(eff), max=3, reason=eff_reason, evidence=[]),
    ]
    return Component(key="debug", name="Debug Test Cases", score=_r(sum(s["score"] for s in subs)), max=20, subs=subs)


def compute_score(
    *,
    challenge: dict[str, Any],
    session: dict[str, Any],
    prompts: list[dict[str, Any]],
    runs: list[dict[str, Any]],
    integrity: list[dict[str, Any]],
) -> ScoreCard:
    """Full scorecard for one session."""
    tokens_used = int(session["tokens_used"])
    components = [
        score_prompt_quality(prompts, runs, challenge, tokens_used),
        score_prompt_improvement(prompts, runs),
        score_tests(runs),
        score_debug(session, runs, prompts, challenge["token_budget"]),
    ]
    flags = [f"{t}: {n}" for t, n in sorted(Counter(e["type"] for e in integrity).items()) if t != "focus_return"]
    token_summary = {
        "total": tokens_used,
        "requests": len(prompts),
        "input": sum(p["tokens_in"] for p in prompts),
        "cached": sum(p["tokens_cached"] for p in prompts),
        "output": sum(p["tokens_out"] for p in prompts),
        "baseline": sum(p["baseline_tokens"] for p in prompts),
        "saved": sum(p["saved_tokens"] for p in prompts),
        "solve": sum(p["total_tokens"] for p in prompts if p["phase"] == "solve"),
        "debug": sum(p["total_tokens"] for p in prompts if p["phase"] == "debug"),
    }
    return ScoreCard(
        total=_r(sum(c["score"] for c in components)),
        components=components,
        integrity_flags=flags,
        token_summary=token_summary,
        computed_at=time.time(),
    )
