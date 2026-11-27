"""Provider interface. Each adapter turns a built context into a reply plus token usage."""

from __future__ import annotations

from typing import Any, Protocol, TypedDict

from ..types import ProviderResult


class ProviderRequest(TypedDict):
    system_blocks: list[str]
    messages: list[dict[str, str]]
    est_input_tokens: int
    cacheable_tokens: int
    is_first_call: bool
    # Fields only the mock reads (a real model sees everything via messages).
    challenge: dict[str, Any]
    lang: str
    phase: str
    conversation_text: str
    prompt: str
    current_code: str
    injected_bug: dict[str, Any] | None
    failing_tests: list[str]


class ProviderError(RuntimeError):
    """A provider failed in a way the candidate should see (message is safe to show)."""


class Provider(Protocol):
    name: str

    def generate(self, request: ProviderRequest) -> ProviderResult: ...
