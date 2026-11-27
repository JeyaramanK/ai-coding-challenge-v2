"""Provider selection: Claude when credentials exist (or forced), otherwise the mock."""

from __future__ import annotations

import os
import shutil
import subprocess

from ..config import settings
from .base import Provider, ProviderError, ProviderRequest
from .mock import MockProvider

__all__ = ["Provider", "ProviderError", "ProviderRequest", "get_provider", "provider_status"]

_cache: dict[str, Provider] = {}


def _claude_credentials_available() -> bool:
    if os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        return True
    ant = shutil.which("ant")
    if not ant:
        return False
    try:
        out = subprocess.run([ant, "auth", "status"], capture_output=True, text=True, timeout=5, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return "(active)" in out.stdout


def _resolve_name(override: str | None = None) -> str:
    choice = (override or settings.ai_provider).lower()
    if choice == "auto":
        return "claude" if _claude_credentials_available() else "mock"
    return choice if choice in {"claude", "mock"} else "mock"


def get_provider(override: str | None = None) -> Provider:
    """Return a cached provider instance (``override`` lets synthetic runs force the mock)."""
    name = _resolve_name(override)
    if name not in _cache:
        if name == "claude":
            from .claude import ClaudeProvider

            _cache[name] = ClaudeProvider()
        else:
            _cache[name] = MockProvider()
    return _cache[name]


def provider_status() -> dict[str, str]:
    name = _resolve_name()
    return {"provider": name, "model": settings.claude_model if name == "claude" else "mock-deterministic-v1"}
