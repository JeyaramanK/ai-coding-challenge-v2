# PromptForge architecture

Last updated: 2026-11-28 02:10 AM IST

This document shows how the pieces fit: the system and its trust boundaries, one AI request end to end,
the session lifecycle, the scoring model and the data model. The product reasoning is in
[`../solution.md`](../solution.md); setup is in [`../README.md`](../README.md).

## Contents
- [1. System overview](#1-system-overview)
- [2. One AI request, end to end](#2-one-ai-request-end-to-end)
- [3. Session lifecycle](#3-session-lifecycle)
- [4. Token optimization engine](#4-token-optimization-engine)
- [5. Scoring model](#5-scoring-model)
- [6. Data model](#6-data-model)
- [7. Security boundaries](#7-security-boundaries)

## 1. System overview

```mermaid
flowchart LR
  subgraph Browser["Browser (untrusted)"]
    LP["Landing page<br/>public/index.html"]
    ADM["Admin console"]
    WS["Candidate workspace<br/>Monaco · chat · token meter"]
    EV["Evaluator dashboard<br/>scorecards · export"]
  end

  subgraph API["FastAPI backend (trusted)"]
    direction TB
    R["Routes + auth<br/>main.py"]
    SES["Session service<br/>sessions.py"]
    CTX["Context engine<br/>context.py"]
    HNT["Prompt analysis + hints<br/>analysis.py"]
    INJ["Bug injector<br/>injector.py"]
    SCO["Scoring engine<br/>scoring.py"]
    EXP["Excel export<br/>export.py"]
    SYN["Synthetic candidates<br/>synthetic.py"]
    EXE["Executor<br/>executor.py"]
  end

  subgraph Sandbox["Sandbox (hostile code)"]
    SB["Subprocess: python -I / node<br/>scrubbed env · 6 s kill<br/>or Docker: no network, read-only"]
  end

  subgraph Providers["AI providers"]
    CL["Claude API<br/>prompt caching · fallbacks"]
    MK["Mock assistant<br/>deterministic, offline"]
  end

  DB[("SQLite<br/>challenges · sessions · prompts<br/>runs · snapshots · integrity")]

  ADM -- "X-Admin-Token" --> R
  EV -- "X-Admin-Token" --> R
  WS -- "X-Session-Token" --> R
  R --> SES
  SES --> HNT
  SES --> CTX
  CTX --> CL
  CTX --> MK
  SES --> EXE
  INJ --> EXE
  EXE --> SB
  SES --> INJ
  SES --> SCO
  R --> EXP
  SYN --> SES
  SES --> DB
  SCO --> DB
  EXP --> DB
```

| Part | Responsibility |
|---|---|
| Routes (`main.py`) | Validate every body with Pydantic, check the admin or session token, map service errors to `{"error": ...}` |
| Session service | Owns the lifecycle; the only writer of session state |
| Context engine | Builds the smallest request that still lets the model work, and the naive baseline for the same turn |
| Prompt analysis | Deterministic features (redundancy, vagueness, test references) used by both hints and scoring |
| Executor | Runs candidate code against tests outside the API process |
| Bug injector | Chooses a catalogue mutation deterministically and keeps it only if it breaks a debug test |
| Scoring engine | Pure function of the stored session, so re-scoring is always identical |

<sub>[↑ Back to contents](#contents)</sub>

## 2. One AI request, end to end

```mermaid
sequenceDiagram
  autonumber
  actor C as Candidate
  participant UI as Workspace (React)
  participant API as FastAPI
  participant A as analysis.py
  participant X as context.py
  participant P as Provider (Claude or mock)
  participant DB as SQLite

  C->>UI: types a prompt
  UI->>API: POST /hint-preview (debounced, spends no tokens)
  API->>A: analyze_prompt + efficiency_hints
  A-->>UI: estimate, hints (pasted code, vague, over cap...)
  C->>UI: Send
  UI->>API: POST /prompt {text, code}
  API->>DB: autosave code, load history + last run
  API->>API: budget locked? per-request cap exceeded? (reject before spending)
  API->>X: build_context(history, code, last run)
  X-->>API: system blocks (cached) + summary + diff + failing tests + prompt, naive baseline
  API->>P: generate(request)
  P-->>API: reply, code, input / cached / output tokens
  API->>DB: store prompt, tokens charged, baseline, saved, hints
  API-->>UI: reply + updated meter
  UI-->>C: reply with Apply button, meter, trend, warnings
```

<sub>[↑ Back to contents](#contents)</sub>

## 3. Session lifecycle

```mermaid
stateDiagram-v2
  [*] --> Solve: join with invite code
  Solve --> Solve: prompt / apply / run tests
  Solve --> Solve: submit with a failing public test
  Solve --> Debug: submit with all public tests passing (hidden tests scored, bug planted)
  Solve --> Done: submit passes and the challenge has no debug tests
  Debug --> Debug: prompt / apply / run / resubmit
  Solve --> Completed: finish or timer runs out (final evaluation)
  Debug --> Completed: finish or timer runs out (final evaluation)
  Done --> Completed: finish
  Completed --> [*]: scorecard computed
```

Bug injection, in order:
1. Order the challenge's bugs for the language by `sha256(session_id:challenge_id)` (or `PF_PIN_BUG`).
2. Apply the first regex mutation that matches the candidate's own code; if none match, use a bug's `fallback_code`.
3. Run the debug tests on the original and the mutated code; keep the mutation only if it newly breaks at least one.
4. Store the original as `pre_bug_code`, replace the candidate's code, and record an `inject` run so the candidate sees what broke.

<sub>[↑ Back to contents](#contents)</sub>

## 4. Token optimization engine

```mermaid
flowchart TB
  subgraph Sent["What the assistant receives"]
    direction TB
    S1["System instructions<br/>static · cache_control"]
    S2["Challenge brief<br/>static · cache_control"]
    S3["Summary of turns older than the last 2<br/>≤ 200 tokens, extractive"]
    S4["Last 2 turns<br/>code blocks elided"]
    S5["Code: full file first time,<br/>then a unified diff, or 'unchanged'"]
    S6["Failing visible tests only<br/>one trimmed line each, max 5"]
    S7["Candidate prompt<br/>pasted editor code replaced by a reference"]
  end
  subgraph Baseline["Naive baseline (computed, never sent)"]
    B1["System + brief + every prior prompt and full reply<br/>+ full code + full test log + raw prompt"]
  end
  Sent --> M["Charged = uncached input + output + 10% of cached input"]
  Baseline --> SV["Saved = baseline estimate − sent estimate"]
  M --> Meter["Token meter: used, remaining, trend,<br/>warnings at 70% / 90%, lock at 100%"]
  SV --> Meter
```

Across the five synthetic candidates this sent about **70% fewer tokens** than the naive baseline.

<sub>[↑ Back to contents](#contents)</sub>

## 5. Scoring model

```mermaid
flowchart LR
  T["Total /100"] --> PQ["Prompt quality /40"]
  T --> PI["Prompt improvement /10"]
  T --> TC["Test cases /30"]
  T --> DB["Debug test cases /20"]
  PQ --> PQ1["Clarity & specificity 10"]
  PQ --> PQ2["Constraints & context use 10"]
  PQ --> PQ3["Token efficiency 10"]
  PQ --> PQ4["Effectiveness 10<br/>prompts to first green run"]
  PI --> PI1["Feedback incorporation 5"]
  PI --> PI2["Pass-rate gain 3"]
  PI --> PI3["Convergence 2"]
  TC --> TC1["Public tests 10"]
  TC --> TC2["Hidden tests 20"]
  DB --> DB1["Debug tests 12"]
  DB --> DB2["Regression suite 5"]
  DB --> DB3["Debug efficiency 3"]
```

Every sub-score stores a plain-language reason and evidence ids (`prompt:N`, `run:N`) that the evaluator
view links to. A prompt counts as having led to a passing run only when the assistant's own code, unmodified,
produced the next green run.

<sub>[↑ Back to contents](#contents)</sub>

## 6. Data model

```mermaid
erDiagram
  CHALLENGES ||--o{ SESSIONS : "has"
  SESSIONS ||--o{ PROMPTS : "sends"
  SESSIONS ||--o{ RUNS : "executes"
  SESSIONS ||--o{ SNAPSHOTS : "autosaves"
  SESSIONS ||--o{ INTEGRITY : "logs"

  CHALLENGES {
    text id PK
    text data "JSON: statement, tests, bugs, budget, mock library"
    real created_at
  }
  SESSIONS {
    text id PK
    text token "per-session bearer token"
    text challenge_id FK
    text candidate_name
    text phase "solve | debug | done"
    text status "active | completed"
    text code
    text pre_bug_code
    text injected_bug "JSON"
    int tokens_used
    text score "JSON scorecard"
    text override "JSON"
  }
  PROMPTS {
    int id PK
    text session_id FK
    int seq
    text text
    text reply
    int total_tokens "charged to budget"
    int baseline_tokens
    int saved_tokens
    text features "JSON"
    text hints "JSON"
  }
  RUNS {
    int id PK
    text session_id FK
    text kind "run | submit | inject | final"
    text code
    text results "JSON per test"
    real public_rate
    real hidden_rate
    real debug_rate
  }
  SNAPSHOTS {
    int id PK
    text session_id FK
    text source "starter | ai | manual | inject"
    text code
  }
  INTEGRITY {
    int id PK
    text session_id FK
    text type "tab_blur | paste_external | evaluator_override"
    text detail
  }
```

<sub>[↑ Back to contents](#contents)</sub>

## 7. Security boundaries

| Boundary | Control |
|---|---|
| Browser → API | Pydantic models with `extra="forbid"` and length limits on every body; constant-time token checks; CORS allowlist |
| Candidate ↔ candidate | Every candidate route requires that session's own token; hidden-test names and the bug never reach candidate responses |
| API → sandbox | Code runs in a separate process (`python -I`) or container with a scrubbed environment (no API keys), a wall-clock kill of the process tree and capped output |
| API → model | The system prompt treats candidate text and code as data; the model reply is rendered through an escape-first markdown renderer |
| Admin | Random admin token per process; the demo login endpoint answers loopback requests only |
| Export | Spreadsheet cells starting with `= + - @` are prefixed to block formula injection |

<sub>[↑ Back to contents](#contents)</sub>
