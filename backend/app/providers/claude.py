"""Claude adapter (Anthropic Python SDK).

* System instructions and the challenge brief are separate system blocks with
  ``cache_control`` so repeat requests read them from the prompt cache (they only
  cache once the prefix passes the model's minimum cacheable length; usage is
  reported honestly either way).
* Server-side refusal fallbacks are enabled (``fallbacks="default"``) - a declined
  request is re-run on a fallback model inside the same call.
* Credentials come from the environment / ``ant auth login`` profile, never code.
"""

from __future__ import annotations

import logging
import time

import anthropic

from ..config import settings
from ..services.analysis import extract_last_code
from ..types import ProviderResult
from .base import ProviderError, ProviderRequest

log = logging.getLogger(__name__)


class ClaudeProvider:
    name = "claude"

    def __init__(self) -> None:
        self._client = anthropic.Anthropic(timeout=60.0, max_retries=2)

    def generate(self, request: ProviderRequest) -> ProviderResult:
        start = time.perf_counter()
        system = [
            {"type": "text", "text": block, "cache_control": {"type": "ephemeral"}}
            for block in request["system_blocks"]
        ]
        try:
            response = self._client.beta.messages.create(
                model=settings.claude_model,
                max_tokens=16000,
                system=system,  # type: ignore[arg-type]
                messages=request["messages"],  # type: ignore[arg-type]
                output_config={"effort": settings.claude_effort},  # type: ignore[typeddict-item]
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
        except anthropic.AuthenticationError as exc:
            raise ProviderError("Claude rejected the credentials. Check ANTHROPIC_API_KEY.") from exc
        except anthropic.RateLimitError as exc:
            raise ProviderError("Claude is rate limiting requests. Wait a moment and retry.") from exc
        except anthropic.BadRequestError as exc:
            log.warning("claude_bad_request", extra={"error": exc.message})
            raise ProviderError("Claude could not process this request.") from exc
        except anthropic.APIStatusError as exc:
            raise ProviderError(f"Claude returned an error ({exc.status_code}). Retry shortly.") from exc
        except anthropic.APIConnectionError as exc:
            raise ProviderError("Could not reach Claude. Check the network connection.") from exc

        if response.stop_reason == "refusal":
            text = "The assistant declined this request. Rephrase it around the coding task."
        else:
            text = "".join(getattr(b, "text", "") for b in response.content if b.type == "text").strip()
        usage = response.usage
        cache_read = usage.cache_read_input_tokens or 0
        cache_write = usage.cache_creation_input_tokens or 0
        return ProviderResult(
            text=text,
            code=extract_last_code(text),
            # Uncached input = fresh tokens + tokens written to cache this call.
            input_tokens=usage.input_tokens + cache_write,
            cached_tokens=cache_read,
            output_tokens=usage.output_tokens,
            provider=self.name,
            model=response.model,
            latency_ms=int((time.perf_counter() - start) * 1000),
        )
