"""Deterministic prompt analysis: token estimates, redundancy detection, efficiency hints.

Everything here is pure (no I/O) so the hint engine and the scoring engine read the
same features, and the same prompt always yields the same verdict.
"""

from __future__ import annotations

import math
import re

from ..types import Hint, PromptFeatures

_CODE_FENCE = re.compile(r"```[a-zA-Z0-9_+-]*\n(.*?)```", re.DOTALL)
_WORD = re.compile(r"[A-Za-z0-9_<>=\[\]]+")

_VAGUE_PHRASES = (
    "fix it", "doesn't work", "does not work", "not working", "help", "do it", "make it work",
    "try again", "still wrong", "fix this", "solve it", "do the task", "again",
)
_GOAL = re.compile(r"\b(write|implement|create|build|fix|generate|make|update|change|refactor|handle|return|correct)\b", re.I)
_IO = re.compile(r"\b(input|output|returns?|list|array|function|signature|takes|parameter|argument)\b", re.I)
_EXAMPLE = re.compile(r"(\[\s*-?\d|e\.g\.|for example|->|=>|such as)", re.I)
_FAILURE = re.compile(r"\b(fail(s|ed|ing)?|error|expected|got|wrong|incorrect|bug|regression|broken|traceback)\b", re.I)
_WHOLE = re.compile(r"(whole file|entire file|full code|complete code|full solution|whole program|rewrite everything|entire code|all the code)", re.I)
_CONSTRAINTS = (
    "sort", "edge", "empty", "complexity", "o(n", "in-place", "in place", "don't", "do not", "without",
    "must", "only", "handle", "negative", "duplicate", "nested", "touch", "adjacent", "inclusive",
    "mutate", "endpoint", "<=", "boundary", "keep", "signature",
)


def estimate_tokens(text: str) -> int:
    """Cheap local estimate (~4 chars/token). Provider usage stays authoritative."""
    return max(1, math.ceil(len(text) / 4)) if text else 0


def extract_code_blocks(text: str) -> list[str]:
    return [m.group(1) for m in _CODE_FENCE.finditer(text)]


def extract_last_code(text: str) -> str | None:
    blocks = extract_code_blocks(text)
    return blocks[-1] if blocks else None


def _norm_lines(code: str) -> list[str]:
    return [ln.strip() for ln in code.splitlines() if len(ln.strip()) > 6]


def _shingles(text: str, n: int = 6) -> set[str]:
    words = [w.lower() for w in _WORD.findall(text)]
    return {" ".join(words[i:i + n]) for i in range(max(0, len(words) - n + 1))}


def pasted_code_ratio(prompt: str, editor_code: str) -> float:
    """Share of the editor's meaningful lines that also appear in the prompt."""
    editor = _norm_lines(editor_code)
    if len(editor) < 3:
        return 0.0
    prompt_lines = set(_norm_lines(prompt))
    return sum(1 for ln in editor if ln in prompt_lines) / len(editor)


def statement_overlap(prompt: str, statement: str) -> float:
    """Share of the prompt's 6-word shingles copied from the challenge statement."""
    p = _shingles(prompt)
    if len(p) < 5:
        return 0.0
    return len(p & _shingles(statement)) / len(p)


def analyze_prompt(prompt: str, editor_code: str, statement: str, test_names: list[str]) -> PromptFeatures:
    """Extract the features both the hint engine and the scorer use."""
    lower = prompt.lower()
    words = len(prompt.split())
    tokens = estimate_tokens(prompt)
    paste_ratio = pasted_code_ratio(prompt, editor_code)
    overlap = statement_overlap(prompt, statement)
    pasted = paste_ratio >= 0.5
    restated = overlap >= 0.5 and words >= 25

    redundant_tokens = 0
    if pasted:
        redundant_tokens += sum(estimate_tokens(b) for b in extract_code_blocks(prompt)) or int(tokens * paste_ratio * 0.8)
    if restated:
        redundant_tokens += int(tokens * overlap)
    redundancy = min(1.0, redundant_tokens / tokens) if tokens else 0.0

    mentioned = [n for n in test_names if n.lower() in lower or n.lower().replace("_", " ") in lower]
    stripped = re.sub(r"[^a-z' ]", " ", lower).strip()
    vague = words < 6 or (words < 14 and any(p in stripped for p in _VAGUE_PHRASES) and not mentioned)

    return PromptFeatures(
        words=words,
        est_tokens=tokens,
        redundancy=round(redundancy, 3),
        pasted_code=pasted,
        restated_statement=restated,
        vague=vague,
        has_examples=bool(_EXAMPLE.search(prompt)),
        has_io_terms=bool(_IO.search(prompt)),
        has_goal=bool(_GOAL.search(prompt)),
        constraint_hits=sorted({c for c in _CONSTRAINTS if c in lower}),
        mentions_tests=mentioned,
        mentions_failure_terms=bool(_FAILURE.search(prompt)),
        asks_whole_file=bool(_WHOLE.search(prompt)),
    )


def efficiency_hints(
    features: PromptFeatures,
    *,
    phase: str,
    per_request_cap: int,
    context_tokens: int,
    prompts_since_last_run: int,
    recent_prompt_count_60s: int,
    last_failing: list[str],
) -> list[Hint]:
    """Actionable, rule-based guidance shown before (and after) a prompt is sent."""
    hints: list[Hint] = []
    if context_tokens > per_request_cap:
        hints.append(Hint(
            code="over_cap", severity="block",
            message=f"This request would use about {context_tokens:,} tokens, above the {per_request_cap:,} per-request cap. Trim the prompt.",
            est_saving=context_tokens - per_request_cap,
        ))
    if features["pasted_code"]:
        hints.append(Hint(
            code="pasted_code", severity="warn",
            message="The assistant already sees your current code. Point at the lines (\"the loop on line 6\") instead of pasting them.",
            est_saving=int(features["est_tokens"] * features["redundancy"]),
        ))
    if features["restated_statement"]:
        hints.append(Hint(
            code="restated_statement", severity="warn",
            message="The challenge statement is already in the assistant's context. Restating it costs tokens without adding information.",
            est_saving=int(features["est_tokens"] * 0.6),
        ))
    if features["vague"]:
        target = f" (for example `{last_failing[0]}`)" if last_failing else ""
        hints.append(Hint(
            code="vague", severity="info",
            message=f"Be specific: name the failing test{target}, what you expected, and what you got. Specific prompts get it right in fewer turns.",
            est_saving=0,
        ))
    if prompts_since_last_run >= 3 or recent_prompt_count_60s >= 3:
        hints.append(Hint(
            code="run_tests_first", severity="info",
            message="Several prompts without running tests. Run them first so your next prompt has concrete feedback to work from.",
            est_saving=0,
        ))
    if features["asks_whole_file"] and len(last_failing) <= 1 and phase in {"solve", "debug"}:
        hints.append(Hint(
            code="whole_file", severity="info",
            message="Only a small fix is needed. Ask for the changed function or lines, not the whole file. Smaller replies use fewer output tokens.",
            est_saving=150,
        ))
    if not hints and features["mentions_tests"]:
        hints.append(Hint(
            code="good_reference", severity="info",
            message="Good: referencing a specific test gives the assistant precise feedback.",
            est_saving=0,
        ))
    return hints
