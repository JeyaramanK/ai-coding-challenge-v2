"""Unit tests for the pure / near-pure engines."""

from __future__ import annotations

from app.services import analysis, context, executor, injector
from app.services.challenges import seed_payload

CH = seed_payload().model_dump(mode="json")
GOOD_PY = (
    "def merge_intervals(intervals):\n    if not intervals:\n        return []\n"
    "    intervals = sorted(intervals, key=lambda iv: iv[0])\n    merged = [list(intervals[0])]\n"
    "    for start, end in intervals[1:]:\n        if start <= merged[-1][1]:\n"
    "            merged[-1][1] = max(merged[-1][1], end)\n        else:\n            merged.append([start, end])\n"
    "    return merged\n"
)
GOOD_JS = (
    "function mergeIntervals(intervals) {\n  if (intervals.length === 0) return [];\n"
    "  const items = [...intervals].sort((a, b) => a[0] - b[0]);\n  const merged = [[...items[0]]];\n"
    "  for (const [start, end] of items.slice(1)) {\n    const last = merged[merged.length - 1];\n"
    "    if (start <= last[1]) {\n      last[1] = Math.max(last[1], end);\n    } else {\n      merged.push([start, end]);\n    }\n  }\n"
    "  return merged;\n}\n"
)


def test_reference_solutions_pass_every_test_in_both_languages() -> None:
    for code, lang in ((GOOD_PY, "python"), (GOOD_JS, "javascript")):
        out = executor.run_tests(code, lang, CH["entrypoint"][lang], CH["tests"])
        assert out["fatal"] is None
        assert all(r["passed"] for r in out["results"]), [r for r in out["results"] if not r["passed"]]


def test_infinite_loop_is_killed_and_reported() -> None:
    out = executor.run_tests("def merge_intervals(x):\n    while True:\n        pass\n", "python", "merge_intervals", CH["tests"][:1])
    assert out["fatal"] and "Timed out" in out["fatal"]
    assert not out["results"][0]["passed"]


def test_sandbox_environment_does_not_leak_secrets(monkeypatch: object) -> None:
    import os

    os.environ["ANTHROPIC_API_KEY"] = "sk-should-not-leak"
    try:
        code = "import os\ndef merge_intervals(x):\n    return os.environ.get('ANTHROPIC_API_KEY', 'absent')\n"
        test = [{"name": "t", "kind": "public", "args": [[]], "expected": "absent", "weight": 1}]
        assert executor.run_tests(code, "python", "merge_intervals", test)["results"][0]["passed"]
    finally:
        del os.environ["ANTHROPIC_API_KEY"]


def test_bug_injection_is_deterministic_and_breaks_a_debug_test() -> None:
    a = injector.inject(CH, "python", GOOD_PY, seed="s1:merge")
    b = injector.inject(CH, "python", GOOD_PY, seed="s1:merge")
    assert a is not None and b is not None
    assert a["id"] == b["id"] and a["mutated_code"] == b["mutated_code"]
    assert a["method"] == "mutation" and a["broken_tests"]
    assert a["mutated_code"] != GOOD_PY


def test_bug_injection_falls_back_when_no_pattern_matches() -> None:
    other = "def merge_intervals(iv):\n    out=[]\n    for s,e in sorted(iv):\n        if out and s<=out[-1][1]: out[-1][1]=max(out[-1][1],e)\n        else: out.append([s,e])\n    return out\n"
    bug = injector.inject(CH, "python", other, seed="x")
    assert bug is not None and bug["method"] == "fallback"


def test_pasted_code_is_detected_and_deduplicated() -> None:
    prompt = f"why does this fail?\n```\n{GOOD_PY}\n```"
    feats = analysis.analyze_prompt(prompt, GOOD_PY, CH["statement_md"], ["touching_intervals"])
    assert feats["pasted_code"] and feats["redundancy"] > 0.5
    assert "candidate pasted their current editor code" in context.dedupe_prompt(prompt, GOOD_PY)


def test_vague_prompt_flagged_and_specific_prompt_not() -> None:
    vague = analysis.analyze_prompt("fix it", "", CH["statement_md"], [])
    specific = analysis.analyze_prompt(
        "touching_intervals fails: [[1,4],[4,5]] should return [[1,5]]; make the overlap check inclusive.",
        "", CH["statement_md"], ["touching_intervals"])
    assert vague["vague"] and not specific["vague"]
    assert specific["mentions_tests"] == ["touching_intervals"]


def test_context_engine_sends_diff_after_first_call_and_beats_baseline() -> None:
    history = [{"seq": i, "text": f"request {i} " * 20, "reply": f"reply {i}\n```python\n{GOOD_PY}```"} for i in range(1, 6)]
    edited = GOOD_PY.replace("<=", "<")
    built = context.build_context(challenge=CH, lang="python", prompt="touching case fails now", editor_code=edited,
                                  ai_seen_code=GOOD_PY, history=history, last_run=None, visible_kinds={"public"})
    assert built["parts"]["code_mode"] == "diff"
    assert built["parts"]["summary"] > 0            # older turns summarised
    assert built["est_input_tokens"] < built["baseline_input_tokens"] * 0.6
