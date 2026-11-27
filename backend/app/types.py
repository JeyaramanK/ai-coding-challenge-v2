"""TypedDicts for structured values passed between services (no dict[str, Any] black holes)."""

from __future__ import annotations

from typing import Any, Literal, TypedDict


class TestResult(TypedDict):
    name: str
    kind: str
    passed: bool
    weight: float
    args: list[Any]
    expected: Any
    got: str | None
    error: str | None


class RunOutcome(TypedDict):
    results: list[TestResult]
    fatal: str | None
    stdout: str
    duration_ms: int
    sandbox: str


class Hint(TypedDict):
    code: str
    severity: Literal["info", "warn", "block"]
    message: str
    est_saving: int


class PromptFeatures(TypedDict):
    words: int
    est_tokens: int
    redundancy: float
    pasted_code: bool
    restated_statement: bool
    vague: bool
    has_examples: bool
    has_io_terms: bool
    has_goal: bool
    constraint_hits: list[str]
    mentions_tests: list[str]
    mentions_failure_terms: bool
    asks_whole_file: bool


class ContextParts(TypedDict):
    system: int
    brief: int
    summary: int
    recent_turns: int
    code: int
    code_mode: Literal["full", "diff", "none"]
    test_feedback: int
    prompt: int


class ProviderResult(TypedDict):
    text: str
    code: str | None
    input_tokens: int
    cached_tokens: int
    output_tokens: int
    provider: str
    model: str
    latency_ms: int


class MeterState(TypedDict):
    budget: int
    used: int
    remaining: int
    pct: float
    level: Literal["ok", "warn", "critical", "exhausted"]
    requests: int
    avg_per_request: int
    est_prompts_left: int
    trend: list[int]
    saved_total: int
    baseline_total: int
    locked: bool
    warning: str | None


class SubScore(TypedDict):
    name: str
    score: float
    max: float
    reason: str
    evidence: list[str]


class Component(TypedDict):
    key: str
    name: str
    score: float
    max: float
    subs: list[SubScore]


class ScoreCard(TypedDict):
    total: float
    components: list[Component]
    integrity_flags: list[str]
    token_summary: dict[str, int]
    computed_at: float
