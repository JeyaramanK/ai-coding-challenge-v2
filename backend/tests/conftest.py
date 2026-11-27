"""Point every test at a throwaway database and the deterministic mock provider."""

from __future__ import annotations

import os
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest

_TMP = Path(tempfile.mkdtemp(prefix="pf-test-"))
os.environ["PF_DB_PATH"] = str(_TMP / "test.db")
os.environ["PF_AI_PROVIDER"] = "mock"
os.environ["PF_ADMIN_TOKEN"] = "test-admin-token"  # noqa: S105 - synthetic test fixture, not a credential


@pytest.fixture(scope="session")
def client() -> Iterator[object]:
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as c:  # runs lifespan: schema, seed challenge, synthetic candidates
        yield c


@pytest.fixture(scope="session")
def admin_headers() -> dict[str, str]:
    return {"X-Admin-Token": "test-admin-token"}
