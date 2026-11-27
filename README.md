# PromptForge: AI-assisted coding assessments

Last updated: 2026-11-28 02:36 AM IST

Candidates solve a timed coding challenge by prompting a built-in AI assistant, run the tests, then find and fix a
bug that is planted in their passing code. Every candidate gets an explainable score out of 100
(Prompt Quality 40 · Prompt Improvement 10 · Test Cases 30 · Debug 20), and every request is token-accounted
against a budget with a live meter, warnings and efficiency hints. The plan and the reasoning behind it are in
[`solution.md`](solution.md); the full architecture is in [`docs/architecture.md`](docs/architecture.md).

**Status:** hackathon prototype (Tier 0). It runs on synthetic data only. See [Known limitations](#known-limitations).

![Candidate workspace: brief and token meter, editor and test results, AI assistant](docs/screenshots/workspace.png)

## Contents
- [Highlights](#highlights)
- [Architecture](#architecture)
- [Screenshots](#screenshots)
- [Quickstart](#quickstart)
- [Demo script](#demo-script)
- [Project structure](#project-structure)
- [What is where](#what-is-where)
- [Configuration](#configuration)
- [Tests and checks](#tests-and-checks)
- [Troubleshooting](#troubleshooting)
- [QA notes](#qa-notes)
- [Credits](#credits)
- [Known limitations](#known-limitations)

## Highlights

| Brief requirement | How PromptForge does it |
|---|---|
| Configure and launch a challenge | Admin console: statement, languages, public/hidden/debug tests, bug catalogue, time limit, token budget, per-request cap; invite code to share |
| Prompt-driven code generation and iteration | Workspace chat with *Apply to editor*, sandboxed test runs, prompt and run history |
| Reproducible bug injection and debugging | On the first all-green submission, a catalogue mutation chosen by session hash is applied and kept only if it breaks a debug test |
| Explainable score out of 100 | Deterministic rubric (40/10/30/20); every sub-score has a reason and clickable evidence |
| Token tracking and context reduction | Cached system blocks, rolling summary, code diffs, trimmed test output, paste dedup, output shaping: **70% fewer tokens** than a naive client across the demo candidates |
| Live token meter, warnings, hints | Budget bar with 70%/90% marks, next-request estimate, per-request trend, spike warning, hints before sending, lock at 100% |
| Five synthetic candidates and Excel export | Scripted personas replayed through the real pipeline; `.xlsx` with Summary, Scorecards, Token Analytics and Integrity Log (with charts) |
| Bonus | Configurable budgets, correctness-vs-tokens scatter, cost per candidate, Claude or offline provider, evaluator override, light and dark themes |

<sub>[↑ Back to contents](#contents)</sub>

## Architecture

```mermaid
flowchart LR
  subgraph Browser["Browser"]
    UI["React app<br/>admin · workspace · evaluator"]
    LP["Static landing page"]
  end
  subgraph Backend["FastAPI backend"]
    API["Routes + auth"]
    SES["Session service"]
    CTX["Context engine<br/>token optimization"]
    SCO["Scoring engine"]
    INJ["Bug injector"]
    EXE["Executor"]
    EXP["Excel export"]
  end
  SB["Sandbox<br/>subprocess or Docker"]
  AI["AI provider<br/>Claude or offline mock"]
  DB[("SQLite")]

  UI -- "REST /api (session or admin token)" --> API
  API --> SES
  SES --> CTX --> AI
  SES --> INJ --> EXE
  SES --> EXE --> SB
  SES --> SCO
  API --> EXP
  SES --> DB
  SCO --> DB
  EXP --> DB
```

How one prompt flows:
1. The workspace sends a debounced **hint preview** while the candidate types. It costs no tokens and returns an estimate plus efficiency hints.
2. On *Send*, the API saves the code and refuses the request if the budget is used up or the request is over the per-request cap.
3. The **context engine** builds the smallest useful request (cached instructions, summary, diff, failing tests) and the naive baseline for the same turn.
4. The provider answers. Tokens are charged as uncached input + output + 10% of cached input, and the saving is recorded.
5. Runs, the planted bug and the final evaluation go through the **executor** into the sandbox. The **scoring engine** turns the stored session into a scorecard.

More diagrams (request sequence, session state machine, token engine, scoring tree, data model, security boundaries): [`docs/architecture.md`](docs/architecture.md).

<sub>[↑ Back to contents](#contents)</sub>

## Screenshots

| Evaluator scorecards | Admin console |
|---|---|
| ![Leaderboard, KPIs, correctness-vs-tokens scatter and cost per candidate](docs/screenshots/evaluator.png) | ![Challenge card with invite code, limits and the scoring rubric](docs/screenshots/admin.png) |

| Landing page |
|---|
| ![Landing page hero: coding tests for AI-assisted developers](docs/screenshots/landing.jpg) |

<sub>[↑ Back to contents](#contents)</sub>

## Quickstart

Prerequisites: Python 3.12, Node 22+.

```bash
# 1. Backend (http://127.0.0.1:8000)
cd backend
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt      # macOS/Linux: .venv/bin/python
.venv/Scripts/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# 2. Frontend (http://localhost:4173), in a second terminal
cd frontend
npm install
npm run build
npx vite preview --port 4173          # or: npm run dev  (http://localhost:5173)
```

Open **http://localhost:4173/** for the landing page, or **http://localhost:4173/app.html** for the app.
On first start, the backend seeds the demo challenge (invite code `MERGE-DEMO`) and replays five synthetic
candidates through the real pipeline, so the scorecards are populated immediately.

<sub>[↑ Back to contents](#contents)</sub>

## Demo script

About 6 minutes, matching `solution.md` §14.

1. **Landing:** `http://localhost:4173/` shows the product and the 70% token saving measured on the demo candidates.
2. **Admin:** go to *Admin* to see the challenge, the invite code, tests (3 public, 6 hidden, 3 debug), the planted-bug catalogue, the budget and the rubric. *Edit* opens the full editor.
3. **Candidate:** go to *Candidate demo* and start with `MERGE-DEMO`.
   - Type a vague prompt (`fix it`). The hint appears **before** sending, and the assistant asks a clarifying question.
   - Send `Write merge_intervals: sort by start, merge overlapping intervals.` → *Apply to editor* → *Run tests*. `touching_intervals` fails.
   - Send `touching_intervals fails: [1,4],[4,5] should give [1,5]. Make the overlap check inclusive and return [] for empty input.` → Apply → *Submit*.
   - All public tests pass, so a **regression is planted**. The banner lists the failing debug tests.
   - Send `debug_touching_pair fails after the regression; check the <= boundary in the merge loop.` → Apply → *Resubmit fix* → *Finish*.
   - The token meter, its trend, "saved by context engine" and the per-reply token chips update after every request.
4. **Evaluator:** go to *Scorecards* for the leaderboard, the correctness-vs-tokens scatter and the cost-per-candidate chart. Open a candidate to see every sub-score's reason with clickable evidence, the session replay, before/with-bug/final code and the integrity log. You can apply an override there.
5. **Export:** *Export to Excel* downloads Summary (with chart), Scorecards, Token Analytics (with chart) and Integrity Log.

The demo runs offline with the deterministic mock assistant. Set `ANTHROPIC_API_KEY` to use Claude.

<sub>[↑ Back to contents](#contents)</sub>

## Project structure

```text
.
├── solution.md                 # PRD / solution design (PM skills)
├── docs/
│   ├── architecture.md         # all architecture diagrams
│   └── screenshots/
├── backend/                    # FastAPI + SQLite
│   ├── app/
│   │   ├── main.py             # routes, auth, logging
│   │   ├── config.py, db.py, schemas.py, types.py, clock.py
│   │   ├── providers/          # claude.py, mock.py
│   │   └── services/           # sessions, context, analysis, executor, injector, scoring, export, synthetic, challenges
│   ├── seeds/merge_intervals.json
│   ├── tests/                  # pytest
│   └── requirements.txt
└── frontend/                   # Vite + React + TypeScript
    ├── public/index.html       # static landing page (taste skill)
    ├── app.html                # React entry
    └── src/
        ├── pages/              # Join, Workspace, Evaluator, SessionDetail, Admin
        ├── components/         # CodeEditor (Monaco), TokenMeter, Markdown, Shell
        ├── lib/                # api, router, types, format
        └── styles/
```

<sub>[↑ Back to contents](#contents)</sub>

## What is where

| Path | What |
|---|---|
| `backend/app/main.py` | FastAPI routes, auth dependencies, JSON logging, error shape |
| `backend/app/services/sessions.py` | Session lifecycle: prompt → apply → run → submit → inject → debug → finish |
| `backend/app/services/context.py` | Token optimization engine: cached system blocks, rolling summary, code diffs, trimmed test feedback, paste dedup, naive baseline |
| `backend/app/services/analysis.py` | Prompt features and the rule-based efficiency hints |
| `backend/app/services/scoring.py` | Explainable, deterministic scoring with reasons and evidence |
| `backend/app/services/injector.py` | Deterministic bug injection, verified to break a debug test |
| `backend/app/services/executor.py` | Sandboxed test runner (subprocess, or Docker with `PF_SANDBOX=docker`) |
| `backend/app/services/synthetic.py` | The five scripted personas replayed through the real pipeline |
| `backend/app/services/export.py` | Excel export (openpyxl) |
| `backend/app/providers/` | `claude.py` (Anthropic SDK, prompt caching, refusal fallbacks), `mock.py` (offline) |
| `backend/seeds/merge_intervals.json` | The demo challenge: tests, bug catalogue, mock library |
| `frontend/public/index.html` | Landing page (built with the taste skill; its gate passes) |
| `frontend/src/pages/` | `Workspace` (candidate), `Evaluator`, `SessionDetail`, `Admin` + `ChallengeEditor`, `Join` |

<sub>[↑ Back to contents](#contents)</sub>

## Configuration

All optional, set as environment variables for the backend.

| Variable | Default | Meaning |
|---|---|---|
| `ANTHROPIC_API_KEY` | unset | When set (or an `ant auth login` profile exists), the assistant uses Claude |
| `PF_AI_PROVIDER` | `auto` | `auto`, `claude` or `mock` |
| `PF_CLAUDE_MODEL` | `claude-opus-5-5` | Claude model id |
| `PF_CLAUDE_EFFORT` | `medium` | Claude effort level |
| `PF_SANDBOX` | `subprocess` | `docker` runs tests in `--network none`, read-only, memory-, CPU- and pid-limited containers |
| `PF_RUN_TIMEOUT_S` | `6` | Wall-clock limit per test run |
| `PF_PIN_BUG` | unset | Pin the planted bug's index for a rehearsed demo (`0`) |
| `PF_ADMIN_TOKEN` | random per start | Admin API token. The local UI fetches it from `/api/auth/demo`, which answers loopback requests only |
| `PF_DB_PATH` | `backend/promptforge.db` | SQLite file. Delete it to reset the demo |

<sub>[↑ Back to contents](#contents)</sub>

## Tests and checks

```bash
cd backend && .venv/Scripts/python -m pytest -q          # 16 tests: executor, injection, context engine, auth, full loop, export
cd frontend && npx tsc --noEmit && npm run build
```

<sub>[↑ Back to contents](#contents)</sub>

## Troubleshooting

- **"Cannot reach the PromptForge server":** the backend is not running on port 8000. The frontend proxies `/api` to it.
- **Build fails with "An Application Control policy has blocked this file":** Windows Smart App Control blocks native bundler binaries. This repo already pins Vite 6 and overrides Rollup with `@rollup/wasm-node`; run `npm install` again after deleting `node_modules`.
- **Admin pages return 401 after a backend restart:** the admin token rotates on every start. The UI retries once automatically, so reload the page.
- **JavaScript runs fail:** Node.js must be on `PATH` for the subprocess sandbox.
- **Reset the demo:** stop the backend, delete `backend/promptforge.db*`, then start it again. The seed and the synthetic candidates are recreated.

<sub>[↑ Back to contents](#contents)</sub>

## QA notes

The UI was checked end to end in Chrome: join, prompt, hint preview, apply, run, submit, planted bug, light and dark themes, evaluator and landing page. Fixes from that pass:

- **Landing page, fragments on the sand (lit) frames:** set to a white surface (`--frag`) so the kit's dark UI ink is readable (hero chat, FAQ terminal, scorecard).
- **Landing page, "Assessments on fewer tokens" statement:** sized by the screen's height as well as its width, so on wide, short windows it no longer runs into the next section.
- **Workspace:** a compact token meter on short screens, fixed-width sparkline bars, wrapped code in the chat, toasts moved off the Send button, expected and actual test values in one format.

The landing page passes the taste skill's checker and gate at 1440, 1024, 820, 768, 390 and 320 px (one waiver, recorded in `frontend/.taste-skill/waivers.json`).

<sub>[↑ Back to contents](#contents)</sub>

## Credits

- `frontend/public/assets/` is the Taste Skill kit (MIT, see `frontend/public/assets/LICENSE-taste-skill`): system CSS/JS, UI fragments, motion and the letters-assemble moment used by the landing page.
- Product icons (Python, JavaScript, Node.js, Docker, Claude) come from SVG Logos (CC0). Product names and logos are trademarks of their owners.
- The planning docs were drafted with the open Product-Manager-Skills library (`prd-development`, `problem-statement`, `user-story-mapping` and others).

<sub>[↑ Back to contents](#contents)</sub>

## Known limitations

- **Sandbox:** the default subprocess sandbox isolates the process, environment and time, but not memory, on Windows. Use `PF_SANDBOX=docker` for container isolation. Neither is production-grade (gVisor/Firecracker would be).
- **Auth:** role tokens only (admin token, per-session candidate token). No user accounts or SSO.
- **Scoring:** the prompt-quality judge is rule-based and deterministic, not an LLM judge. The rules and weights are in `scoring.py`.
- **Token counts:** the mock provider and the naive baseline use a ~4-characters-per-token estimate. With Claude, usage comes from the API. Cached input counts at 10% toward the budget.
- **Offline assistant:** it only knows the seeded challenge. Custom challenges need `ANTHROPIC_API_KEY`.
- **Landing page:** the name "PromptForge" has not been searched for conflicts (`frontend/public/names.json`), the canonical domain is still to come, and contact uses a `.example` stand-in.

<sub>[↑ Back to contents](#contents)</sub>
