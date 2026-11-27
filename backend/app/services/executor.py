"""Isolated code execution against a challenge's test cases.

Two sandboxes:
  * ``subprocess`` (default): a fresh temp dir per run, an isolated interpreter
    (``python -I``), a scrubbed environment, a wall-clock timeout that kills the
    whole process tree, and capped output.
  * ``docker``: the same harness inside ``--network none``, read-only, memory /
    CPU / pid-limited containers. Needs a running daemon.

Candidate code never runs in the API process. TODO(tier-1): swap the subprocess
sandbox for gVisor/Firecracker before real candidates; on Windows there are no
rlimits, so memory is bounded only in docker mode.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from ..config import settings
from ..types import RunOutcome, TestResult

log = logging.getLogger(__name__)

_MARKER = "__PF_RESULTS__"
_MAX_OUTPUT = 200_000

_PY_HARNESS = r'''
import contextlib, copy, importlib.util, io, json, sys
MARK = "__PF_RESULTS__"
entry = sys.argv[1]
with open("cases.json", encoding="utf-8") as fh:
    cases = json.load(fh)
buf = io.StringIO()
def norm(v):
    return json.loads(json.dumps(v, default=repr))
def emit(payload):
    sys.__stdout__.write("\n" + MARK + json.dumps(payload) + "\n")
try:
    spec = importlib.util.spec_from_file_location("solution", "solution.py")
    mod = importlib.util.module_from_spec(spec)
    with contextlib.redirect_stdout(buf):
        spec.loader.exec_module(mod)
except BaseException as exc:
    emit({"fatal": f"{type(exc).__name__}: {exc}", "results": [], "stdout": buf.getvalue()[-4000:]})
    sys.exit(0)
fn = getattr(mod, entry, None)
if not callable(fn):
    emit({"fatal": f"Function '{entry}' is not defined", "results": [], "stdout": buf.getvalue()[-4000:]})
    sys.exit(0)
results = []
for case in cases:
    item = {"name": case["name"], "got": None, "error": None, "passed": False}
    try:
        with contextlib.redirect_stdout(buf):
            got = fn(*copy.deepcopy(case["args"]))
        got_n = norm(got)
        item["got"] = json.dumps(got_n)[:500]
        item["passed"] = got_n == norm(case["expected"])
    except BaseException as exc:
        item["error"] = f"{type(exc).__name__}: {exc}"[:500]
    results.append(item)
emit({"fatal": None, "results": results, "stdout": buf.getvalue()[-4000:]})
'''

_JS_HARNESS = r'''
const fs = require("fs");
const MARK = "__PF_RESULTS__";
const entry = process.argv[2];
const cases = JSON.parse(fs.readFileSync("cases.json", "utf8"));
const out = [];
const origLog = console.log;
console.log = (...a) => { out.push(a.map(String).join(" ")); };
const emit = (p) => process.stdout.write("\n" + MARK + JSON.stringify(p) + "\n");
const stdout = () => out.join("\n").slice(-4000);
let fn;
try {
  const mod = require("./solution.js");
  fn = mod.__entry;
} catch (e) {
  emit({ fatal: `${e.name}: ${e.message}`, results: [], stdout: stdout() });
  process.exit(0);
}
if (typeof fn !== "function") {
  emit({ fatal: `Function '${entry}' is not defined`, results: [], stdout: stdout() });
  process.exit(0);
}
const norm = (v) => JSON.parse(JSON.stringify(v === undefined ? null : v));
const results = [];
for (const c of cases) {
  const item = { name: c.name, got: null, error: null, passed: false };
  try {
    const got = norm(fn(...structuredClone(c.args)));
    item.got = JSON.stringify(got).slice(0, 500);
    item.passed = JSON.stringify(got) === JSON.stringify(norm(c.expected));
  } catch (e) {
    item.error = `${e && e.name}: ${e && e.message}`.slice(0, 500);
  }
  results.push(item);
}
emit({ fatal: null, results, stdout: stdout() });
'''


def _kill_tree(proc: subprocess.Popen[bytes]) -> None:
    if sys.platform == "win32":
        subprocess.run(
            ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    else:
        proc.kill()


def _scrubbed_env() -> dict[str, str]:
    # Only what interpreters need to start - no API keys or tokens leak in.
    keep = ("PATH", "SYSTEMROOT", "TEMP", "TMP", "LANG")
    return {k: os.environ[k] for k in keep if k in os.environ}


def _command(lang: str, workdir: Path, entry: str) -> list[str]:
    if settings.sandbox == "docker":
        image = "python:3.12-slim" if lang == "python" else "node:22-slim"
        inner = ["python", "-I", "harness.py", entry] if lang == "python" else ["node", "harness.js", entry]
        return [
            "docker", "run", "--rm", "--network", "none", "--memory", "256m", "--cpus", "1",
            "--pids-limit", "64", "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
            "-v", f"{workdir}:/work:ro", "-w", "/work", image, *inner,
        ]
    if lang == "python":
        return [sys.executable, "-I", "harness.py", entry]
    node = shutil.which("node")
    if node is None:
        raise RuntimeError("Node.js is not installed; JavaScript runs are unavailable")
    return [node, "harness.js", entry]


def run_tests(code: str, lang: str, entry: str, tests: list[dict[str, Any]]) -> RunOutcome:
    """Execute ``code`` against ``tests`` and return per-test results.

    Args:
        code: candidate source.
        lang: "python" or "javascript".
        entry: function name the tests call.
        tests: dicts with name/kind/args/expected/weight.

    Never raises for candidate faults; infrastructure errors surface as ``fatal``.
    """
    start = time.perf_counter()
    cases = [{"name": t["name"], "args": t["args"], "expected": t["expected"]} for t in tests]
    with tempfile.TemporaryDirectory(prefix="pf-run-") as tmp:
        workdir = Path(tmp)
        (workdir / "cases.json").write_text(json.dumps(cases), encoding="utf-8")
        if lang == "python":
            (workdir / "solution.py").write_text(code, encoding="utf-8")
            (workdir / "harness.py").write_text(_PY_HARNESS, encoding="utf-8")
        else:
            export = (
                f"\nmodule.exports = {{ __entry: typeof {entry} !== 'undefined' ? {entry} : undefined }};\n"
            )
            (workdir / "solution.js").write_text(code + export, encoding="utf-8")
            (workdir / "harness.js").write_text(_JS_HARNESS, encoding="utf-8")

        fatal: str | None = None
        raw = ""
        try:
            proc = subprocess.Popen(
                _command(lang, workdir, entry),
                cwd=workdir,
                env=_scrubbed_env(),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                stdin=subprocess.DEVNULL,
            )
            try:
                out_b, err_b = proc.communicate(timeout=settings.run_timeout_s)
                raw = out_b[:_MAX_OUTPUT].decode("utf-8", "replace")
                if proc.returncode != 0 and _MARKER not in raw:
                    fatal = err_b[-2000:].decode("utf-8", "replace").strip() or f"exit code {proc.returncode}"
            except subprocess.TimeoutExpired:
                _kill_tree(proc)
                proc.communicate()
                fatal = f"Timed out after {settings.run_timeout_s:.0f}s (infinite loop?)"
        except (OSError, RuntimeError) as exc:
            log.error("sandbox_start_failed", extra={"error": str(exc)})
            fatal = f"Sandbox unavailable: {exc}"

    payload: dict[str, Any] = {"fatal": fatal, "results": [], "stdout": ""}
    if fatal is None:
        marker_at = raw.rfind(_MARKER)
        if marker_at == -1:
            payload["fatal"] = "No results produced"
        else:
            try:
                payload = json.loads(raw[marker_at + len(_MARKER):].strip().splitlines()[0])
            except (json.JSONDecodeError, IndexError):
                payload["fatal"] = "Malformed harness output"

    by_name = {r["name"]: r for r in payload.get("results", [])}
    results: list[TestResult] = []
    for t in tests:
        r = by_name.get(t["name"], {})
        results.append(
            TestResult(
                name=t["name"],
                kind=t["kind"],
                passed=bool(r.get("passed", False)),
                weight=float(t.get("weight", 1.0)),
                args=t["args"],
                expected=t["expected"],
                got=r.get("got"),
                error=r.get("error") or (payload.get("fatal") if not r else None),
            )
        )
    return RunOutcome(
        results=results,
        fatal=payload.get("fatal"),
        stdout=str(payload.get("stdout", ""))[-4000:],
        duration_ms=int((time.perf_counter() - start) * 1000),
        sandbox=settings.sandbox,
    )


def weighted_rate(results: list[TestResult], kind: str | None = None) -> float | None:
    """Weighted pass rate for one test kind (None when no tests of that kind)."""
    picked = [r for r in results if kind is None or r["kind"] == kind]
    total = sum(r["weight"] for r in picked)
    if not picked or total == 0:
        return None
    return sum(r["weight"] for r in picked if r["passed"]) / total
