"""Pydantic models for every request body (the trust boundary) and challenge config."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Language = Literal["python", "javascript"]
TestKind = Literal["public", "hidden", "debug"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TestCase(_Strict):
    name: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9_\- ]+$")
    kind: TestKind
    args: list[Any] = Field(max_length=10)
    expected: Any
    weight: float = Field(default=1.0, gt=0, le=10)
    description: str = Field(default="", max_length=300)


class BugTemplate(_Strict):
    id: str = Field(min_length=1, max_length=40)
    description: str = Field(max_length=300)
    lang: Language
    find: str = Field(min_length=1, max_length=300, description="Regex applied once to candidate code")
    replace: str = Field(max_length=300)
    fallback_code: str | None = Field(default=None, max_length=8000)
    keywords: list[str] = Field(default_factory=list, max_length=20)


class MockVariant(_Strict):
    requires: list[str] = Field(default_factory=list, max_length=10)
    note: str = Field(default="", max_length=400)
    code: dict[Language, str]


class MockLibrary(_Strict):
    features: dict[str, list[str]] = Field(default_factory=dict)
    variants: list[MockVariant] = Field(default_factory=list, max_length=20)
    empty_guard: dict[Language, str] = Field(default_factory=dict)


class ChallengeIn(_Strict):
    title: str = Field(min_length=3, max_length=120)
    summary: str = Field(default="", max_length=300)
    statement_md: str = Field(min_length=10, max_length=8000)
    difficulty: Literal["easy", "medium", "hard"] = "medium"
    languages: list[Language] = Field(min_length=1, max_length=2)
    entrypoint: dict[Language, str]
    starter_code: dict[Language, str]
    time_limit_s: int = Field(default=1800, ge=120, le=7200)
    token_budget: int = Field(default=20000, ge=2000, le=500000)
    per_request_cap: int = Field(default=4000, ge=200, le=50000)
    ref_solve_tokens: int = Field(default=6000, ge=100, le=500000)
    warn_levels: tuple[float, float] = (0.7, 0.9)
    tests: list[TestCase] = Field(min_length=1, max_length=60)
    bugs: list[BugTemplate] = Field(default_factory=list, max_length=12)
    mock: MockLibrary | None = None

    @field_validator("entrypoint")
    @classmethod
    def _identifiers(cls, value: dict[str, str]) -> dict[str, str]:
        for name in value.values():
            if not name.isidentifier():
                raise ValueError(f"entrypoint {name!r} is not a valid identifier")
        return value

    @model_validator(mode="after")
    def _consistent(self) -> ChallengeIn:
        for lang in self.languages:
            if lang not in self.entrypoint or lang not in self.starter_code:
                raise ValueError(f"entrypoint and starter_code required for {lang}")
        kinds = {t.kind for t in self.tests}
        if "public" not in kinds:
            raise ValueError("at least one public test is required")
        names = [t.name for t in self.tests]
        if len(names) != len(set(names)):
            raise ValueError("test names must be unique")
        if self.ref_solve_tokens >= self.token_budget:
            raise ValueError("ref_solve_tokens must be below token_budget")
        return self


class JoinIn(_Strict):
    invite_code: str = Field(min_length=4, max_length=64)
    candidate_name: str = Field(min_length=1, max_length=60)
    lang: Language = "python"


class CodeIn(_Strict):
    code: str = Field(max_length=20000)
    source: Literal["manual", "ai"] = "manual"


class PromptIn(_Strict):
    text: str = Field(min_length=1, max_length=12000)
    code: str = Field(max_length=20000)


class HintPreviewIn(_Strict):
    text: str = Field(max_length=12000)
    code: str = Field(max_length=20000)


class IntegrityIn(_Strict):
    type: Literal["tab_blur", "paste_external", "large_paste", "devtools", "focus_return"]
    detail: str = Field(default="", max_length=300)


class OverrideIn(_Strict):
    total: float = Field(ge=0, le=100)
    note: str = Field(min_length=5, max_length=500)


class ApplyIn(_Strict):
    prompt_seq: int = Field(ge=1)
