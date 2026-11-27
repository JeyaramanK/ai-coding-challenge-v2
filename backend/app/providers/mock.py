"""Deterministic offline assistant used for demos and synthetic candidates.

It behaves like a reasonable model whose output quality depends on the prompt:
each challenge ships a ``mock`` library of code variants gated on *features*
(keywords the candidate mentioned anywhere in the conversation). Vague requests
get a clarifying question; specific debug requests get a targeted fix.
Token usage is estimated with the same tokenizer heuristic as the baseline and
the cache is simulated (static prefix counts as cached after the first call).
"""

from __future__ import annotations

import re
import time
from typing import Any

from ..services.analysis import estimate_tokens
from ..types import ProviderResult
from .base import ProviderRequest

_VAGUE = re.compile(r"^\s*(fix( it| this)?|help|again|try again|it doesn'?t work|not working|still wrong|do it)\W*$", re.I)


def _features(library: dict[str, Any], text: str) -> set[str]:
    lower = text.lower()
    return {name for name, words in library.get("features", {}).items() if any(w.lower() in lower for w in words)}


def _render(library: dict[str, Any], variant: dict[str, Any], lang: str, feats: set[str]) -> str:
    guard = library.get("empty_guard", {}).get(lang, "") if "empty" in feats else ""
    return str(variant["code"][lang]).replace("{{EMPTY_GUARD}}", guard)


def _best_variant(library: dict[str, Any], feats: set[str]) -> dict[str, Any] | None:
    eligible = [v for v in library.get("variants", []) if set(v.get("requires", [])) <= feats]
    return max(eligible, key=lambda v: len(v.get("requires", [])), default=None)


def _fence(lang: str, code: str) -> str:
    return f"```{lang}\n{code.rstrip()}\n```"


class MockProvider:
    name = "mock"

    def generate(self, request: ProviderRequest) -> ProviderResult:
        start = time.perf_counter()
        text, code = self._reply(request)
        cached = 0 if request["is_first_call"] else request["cacheable_tokens"]
        return ProviderResult(
            text=text,
            code=code,
            input_tokens=max(0, request["est_input_tokens"] - cached),
            cached_tokens=cached,
            output_tokens=estimate_tokens(text),
            provider=self.name,
            model="mock-deterministic-v1",
            latency_ms=int((time.perf_counter() - start) * 1000) + 350,
        )

    def _reply(self, req: ProviderRequest) -> tuple[str, str | None]:
        lang = req["lang"]
        library = req["challenge"].get("mock") or {}
        prompt = req["prompt"].strip()

        if _VAGUE.match(prompt) or len(prompt.split()) < 3:
            target = f" `{req['failing_tests'][0]}`" if req["failing_tests"] else ""
            return (
                f"I need more detail to act on that. Which behaviour is wrong? For example, what does{target or ' the failing test'} "
                "expect, and what does the code return instead?",
                None,
            )

        if req["phase"] == "debug" and req["injected_bug"]:
            return self._debug_reply(req, library)

        if not library.get("variants"):
            return (
                "The offline mock assistant only knows the seeded challenges. Set ANTHROPIC_API_KEY to use Claude for custom challenges.",
                None,
            )
        feats = _features(library, req["conversation_text"])
        variant = _best_variant(library, feats)
        if variant is None:
            return ("Could you describe the expected behaviour in a little more detail?", None)
        code = _render(library, variant, lang, feats)
        return f"{variant.get('note', 'Here is an implementation.')}\n\n{_fence(lang, code)}", code

    def _debug_reply(self, req: ProviderRequest, library: dict[str, Any]) -> tuple[str, str | None]:
        bug = req["injected_bug"] or {}
        lower = req["prompt"].lower()
        specific = any(k.lower() in lower for k in bug.get("keywords", [])) or any(
            t.lower() in lower for t in req["failing_tests"]
        )
        original = bug.get("original_code")
        if specific and original:
            # A precise prompt gets a precise fix: restore the original comparison.
            return (
                "Found it: the regression is on the line that "
                f"{'compares the boundary' if 'boundary' in bug.get('id', '') else 'extends the merged range'}. "
                "Restored the correct logic; nothing else changed.\n\n" + _fence(req["lang"], original),
                original,
            )
        if re.search(r"\b(fail|bug|regression|broken|wrong|error)\b", lower) and library.get("variants"):
            feats = _features(library, req["conversation_text"]) | {"sort", "touching"}
            variant = _best_variant(library, feats)
            if variant:
                rewrite = _render(library, variant, req["lang"], feats)
                return (
                    "I could not pinpoint the regression from the description, so here is a full rewrite of the function.\n\n"
                    + _fence(req["lang"], rewrite),
                    rewrite,
                )
        return (
            "I looked at the code but need more to go on. Which test fails, and what output does it expect versus what it gets?",
            None,
        )
