"""PromptForge API (FastAPI).

Auth model (hackathon tier):
  * Admin/evaluator routes require ``X-Admin-Token`` (random per process unless
    PF_ADMIN_TOKEN is set). ``/api/auth/demo`` hands it to the local UI, loopback only.
  * Candidate routes require the per-session ``X-Session-Token`` issued on join.
"""

from __future__ import annotations

import json
import logging
import secrets
import sys
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Header, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool

from . import db
from .config import settings
from .providers import provider_status
from .schemas import (
    ApplyIn, ChallengeIn, CodeIn, HintPreviewIn, IntegrityIn, JoinIn, OverrideIn, PromptIn,
)
from .services import challenges, export, sessions, synthetic
from .services.challenges import NotFound
from .services.sessions import ServiceError


class _JsonFormatter(logging.Formatter):
    _skip = set(logging.LogRecord("", 0, "", 0, "", (), None).__dict__) | {"message"}

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {"level": record.levelname, "logger": record.name, "message": record.getMessage(),
                                   "ts": round(record.created, 3)}
        payload.update({k: v for k, v in record.__dict__.items() if k not in self._skip})
        return json.dumps(payload, default=str)


def _configure_logging() -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(_JsonFormatter())
    root = logging.getLogger("app")
    root.handlers[:] = [handler]
    root.setLevel(logging.INFO)
    root.propagate = False


log = logging.getLogger("app.api")


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    _configure_logging()
    db.init_db()
    challenges.ensure_seed()
    await run_in_threadpool(synthetic.ensure_synthetic)
    log.info("startup", extra={**provider_status(), "sandbox": settings.sandbox, "db": str(settings.db_path)})
    yield


app = FastAPI(title="PromptForge API", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware, allow_origins=list(settings.cors_origins), allow_methods=["GET", "POST", "PUT"],
    allow_headers=["Content-Type", "X-Admin-Token", "X-Session-Token"], expose_headers=["Content-Disposition"],
)


@app.middleware("http")
async def _access_log(request: Request, call_next: Any) -> Response:
    start = time.perf_counter()
    response: Response = await call_next(request)
    if request.url.path.startswith("/api"):
        log.info("request", extra={"method": request.method, "path": request.url.path, "status": response.status_code,
                                   "duration_ms": int((time.perf_counter() - start) * 1000)})
    return response


@app.exception_handler(ServiceError)
async def _service_error(_: Request, exc: ServiceError) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content={"error": exc.message})


@app.exception_handler(NotFound)
async def _not_found(_: Request, exc: NotFound) -> JSONResponse:
    return JSONResponse(status_code=404, content={"error": "Not found"})


@app.exception_handler(RequestValidationError)
async def _invalid(_: Request, exc: RequestValidationError) -> JSONResponse:
    first = exc.errors()[0] if exc.errors() else {}
    where = ".".join(str(p) for p in first.get("loc", [])[1:])
    return JSONResponse(status_code=422, content={"error": f"{where}: {first.get('msg', 'invalid input')}".strip(": "),
                                                  "details": exc.errors()[:5]})


# --------------------------------------------------------------------------- auth deps

def require_admin(x_admin_token: Annotated[str | None, Header()] = None) -> None:
    if not x_admin_token or not secrets.compare_digest(x_admin_token, settings.admin_token):
        raise ServiceError("Admin token required", 401)


def require_session(session_id: str, x_session_token: Annotated[str | None, Header()] = None) -> str:
    sessions.authorize(session_id, x_session_token)
    return session_id


Admin = Depends(require_admin)
CandidateSession = Annotated[str, Depends(require_session)]


# --------------------------------------------------------------------------- public

@app.get("/api/health")
def health() -> dict[str, Any]:
    with db.connect() as conn:
        conn.execute("SELECT 1").fetchone()
    return {"status": "ok", **provider_status(), "sandbox": settings.sandbox}


@app.post("/api/auth/demo")
def demo_login(request: Request) -> dict[str, str]:
    host = request.client.host if request.client else ""
    if not settings.demo_login or host not in {"127.0.0.1", "::1", "localhost", "testclient"}:
        raise ServiceError("Demo login is only available on this machine", 403)
    return {"admin_token": settings.admin_token}


@app.post("/api/sessions")
def join(body: JoinIn) -> dict[str, Any]:
    try:
        joined = sessions.join(body.invite_code, body.candidate_name, body.lang)
    except NotFound:
        raise ServiceError("Unknown invite code", 404) from None
    return {**joined, "state": sessions.candidate_state(joined["session_id"])}


@app.get("/api/invites/{code}")
def invite_info(code: str) -> dict[str, Any]:
    ch = challenges.get_by_invite(code)
    return {"title": ch["title"], "summary": ch.get("summary", ""), "languages": ch["languages"],
            "time_limit_s": ch["time_limit_s"], "token_budget": ch["token_budget"], "difficulty": ch["difficulty"]}


# --------------------------------------------------------------------------- candidate

@app.get("/api/sessions/{session_id}")
def get_session(session_id: CandidateSession) -> dict[str, Any]:
    sessions.expire_if_due(session_id)
    return sessions.candidate_state(session_id)


@app.put("/api/sessions/{session_id}/code")
def save_code(session_id: CandidateSession, body: CodeIn) -> dict[str, Any]:
    return sessions.autosave(session_id, body.code, body.source)


@app.post("/api/sessions/{session_id}/hint-preview")
def hint_preview(session_id: CandidateSession, body: HintPreviewIn) -> dict[str, Any]:
    return sessions.hint_preview(session_id, body.text, body.code)


@app.post("/api/sessions/{session_id}/prompt")
def prompt(session_id: CandidateSession, body: PromptIn) -> dict[str, Any]:
    return sessions.send_prompt(session_id, body.text, body.code)


@app.post("/api/sessions/{session_id}/apply")
def apply(session_id: CandidateSession, body: ApplyIn) -> dict[str, Any]:
    return sessions.apply_code(session_id, body.prompt_seq)


@app.post("/api/sessions/{session_id}/run")
def run(session_id: CandidateSession, body: CodeIn) -> dict[str, Any]:
    return sessions.run_public(session_id, body.code)


@app.post("/api/sessions/{session_id}/submit")
def submit(session_id: CandidateSession, body: CodeIn) -> dict[str, Any]:
    return sessions.submit(session_id, body.code)


@app.post("/api/sessions/{session_id}/finish")
def finish(session_id: CandidateSession) -> dict[str, Any]:
    card = sessions.finish(session_id)
    return {"total": card["total"], "components": [{"name": c["name"], "score": c["score"], "max": c["max"]} for c in card["components"]]}


@app.post("/api/sessions/{session_id}/integrity")
def integrity(session_id: CandidateSession, body: IntegrityIn) -> dict[str, bool]:
    sessions.log_integrity(session_id, body.type, body.detail)
    return {"ok": True}


# --------------------------------------------------------------------------- admin / evaluator

@app.get("/api/admin/challenges", dependencies=[Admin])
def list_challenges() -> list[dict[str, Any]]:
    return challenges.list_all()


@app.get("/api/admin/challenges/{cid}", dependencies=[Admin])
def get_challenge(cid: str) -> dict[str, Any]:
    return challenges.get(cid)


@app.post("/api/admin/challenges", dependencies=[Admin])
def create_challenge(body: ChallengeIn) -> dict[str, Any]:
    return challenges.create(body)


@app.put("/api/admin/challenges/{cid}", dependencies=[Admin])
def update_challenge(cid: str, body: ChallengeIn) -> dict[str, Any]:
    return challenges.update(cid, body)


@app.get("/api/admin/challenges/{cid}/sessions", dependencies=[Admin])
def challenge_sessions(cid: str) -> dict[str, Any]:
    ch = challenges.get(cid)
    return {"challenge": {"id": ch["id"], "title": ch["title"], "token_budget": ch["token_budget"],
                          "ref_solve_tokens": ch["ref_solve_tokens"], "invite_code": ch["invite_code"]},
            "sessions": sessions.list_for_challenge(cid)}


@app.post("/api/admin/challenges/{cid}/synthetic", dependencies=[Admin])
def regenerate_synthetic(cid: str) -> list[dict[str, Any]]:
    return synthetic.generate(cid)


@app.get("/api/admin/sessions/{session_id}", dependencies=[Admin])
def session_detail(session_id: str) -> dict[str, Any]:
    return sessions.evaluator_detail(session_id)


@app.post("/api/admin/sessions/{session_id}/rescore", dependencies=[Admin])
def rescore(session_id: str) -> dict[str, Any]:
    return dict(sessions.rescore(session_id))


@app.post("/api/admin/sessions/{session_id}/override", dependencies=[Admin])
def override(session_id: str, body: OverrideIn) -> dict[str, Any]:
    return sessions.override(session_id, body.total, body.note)


@app.get("/api/admin/challenges/{cid}/export.xlsx", dependencies=[Admin])
def export_xlsx(cid: str) -> Response:
    data = export.build_workbook(cid)
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="promptforge-{cid}-scorecards.xlsx"'},
    )
