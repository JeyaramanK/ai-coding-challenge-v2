"""Runtime configuration, read once from environment variables.

No secrets are hardcoded: the Anthropic key is resolved by the SDK from the
environment (ANTHROPIC_API_KEY / `ant auth login` profile), and the admin token is
generated per process unless ADMIN_TOKEN is supplied.
"""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    """Immutable process settings."""

    db_path: Path = field(
        default_factory=lambda: Path(os.environ.get("PF_DB_PATH", BASE_DIR / "promptforge.db"))
    )
    # "auto" -> Claude when credentials exist, otherwise the deterministic mock.
    ai_provider: str = field(default_factory=lambda: os.environ.get("PF_AI_PROVIDER", "auto"))
    claude_model: str = field(default_factory=lambda: os.environ.get("PF_CLAUDE_MODEL", "claude-opus-5-5"))
    claude_effort: str = field(default_factory=lambda: os.environ.get("PF_CLAUDE_EFFORT", "medium"))
    # "subprocess" (default) or "docker" (needs a running daemon + python/node images).
    sandbox: str = field(default_factory=lambda: os.environ.get("PF_SANDBOX", "subprocess"))
    run_timeout_s: float = field(default_factory=lambda: float(os.environ.get("PF_RUN_TIMEOUT_S", "6")))
    # Pin the injected bug index for a rehearsed demo; empty = deterministic hash.
    pin_bug: str = field(default_factory=lambda: os.environ.get("PF_PIN_BUG", ""))
    admin_token: str = field(
        default_factory=lambda: os.environ.get("PF_ADMIN_TOKEN") or secrets.token_urlsafe(24)
    )
    # Loopback-only demo login hands the admin token to the local UI.
    demo_login: bool = field(default_factory=lambda: _env_bool("PF_DEMO_LOGIN", True))
    cors_origins: tuple[str, ...] = field(
        default_factory=lambda: tuple(
            o.strip()
            for o in os.environ.get(
                "PF_CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
            ).split(",")
            if o.strip()
        )
    )


settings = Settings()
