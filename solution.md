# PromptForge — AI-Assisted Coding Challenge Assessment Platform

> **Solution document / PRD (living document, v0.1).** It is the base we build from. The structure follows the `prd-development` workflow, and parts were written with `problem-statement`, `proto-persona`, `jobs-to-be-done`, `context-engineering-advisor`, `user-story-mapping`, `user-story` and `storyboard`.
>
> Gap tags: 🔶 **Assumption**: plausible but not yet checked. 🔵 **Open Question**: needs a decision from the team.
>
> "PromptForge" is a working name. 🔵 Rename if you like.

---

## Table of Contents
1. [Executive Summary](#1-executive-summary)
2. [Problem Statement](#2-problem-statement)
3. [Target Users & Personas](#3-target-users--personas)
4. [Strategic Context](#4-strategic-context)
5. [Solution Overview](#5-solution-overview)
6. [Scoring Model (Explainable, /100)](#6-scoring-model-explainable-100)
7. [Token Optimization Engine](#7-token-optimization-engine)
8. [Bug Injection & Debug Phase](#8-bug-injection--debug-phase)
9. [System Architecture & Tech Stack](#9-system-architecture--tech-stack)
10. [Data Model & API](#10-data-model--api)
11. [User Story Map & Release Slices](#11-user-story-map--release-slices)
12. [Key User Stories (Gherkin)](#12-key-user-stories-gherkin)
13. [Synthetic Candidates & Export](#13-synthetic-candidates--export)
14. [Demo Script (Storyboard)](#14-demo-script-storyboard)
15. [Success Metrics](#15-success-metrics)
16. [Out of Scope](#16-out-of-scope)
17. [Risks & Mitigations](#17-risks--mitigations)
18. [Build Plan](#18-build-plan)
19. [Open Questions & Assumptions](#19-open-questions--assumptions)
20. [Requirements Traceability](#20-requirements-traceability)

---

## 1. Executive Summary

Today's coding assessments check whether code works. They don't check whether a developer can **direct an AI well**: write a clear prompt, check what comes back, fix a regression, and avoid wasting model calls doing it. **PromptForge** is a timed assessment workspace with:

- an embedded AI assistant,
- a sandboxed test runner, and
- a **controlled bug injection** that starts once the candidate's first submission passes.

Each candidate gets an **explainable score out of 100**: Prompt Quality 40, Prompt Improvement 10, Test Cases 30, Debug Test Cases 20. Every point traces back to specific evidence: a prompt, a test run or a diff.

A **token optimization engine** cuts the context sent on every request. It uses a reusable cached system prompt, rolling summaries of older turns, diff-only code context and trimmed test output. A **live token meter** shows the candidate their remaining budget, their usage trend and hints for writing more efficient prompts. Evaluators review sessions, compare candidates and export the scorecards with token analytics to Excel.

**Demo promise:** an admin configures one challenge, a candidate solves it with AI, a bug is injected and fixed, a score is produced with reasons, the token meter warns the candidate, and the evaluator sees five candidates side by side and exports them to Excel.

---

## 2. Problem Statement

**Problem statement (`problem-statement` format):**

> **I am** a hiring manager or engineering lead assessing developers who will work with AI coding tools every day.
> **I am trying to** find out who can direct an AI to correct, verified code efficiently.
> **But** today's tests only score the final code (or ban AI completely). They can't see how the candidate prompted, checked or debugged, and AI usage during assessments costs money nobody tracks.
> **Because** no assessment tool records the prompt → output → test → revision loop or measures token efficiency.
> **Which makes me feel** unsure about hires and cost overruns, and unable to defend scores to candidates or stakeholders.

**Why it hurts:**
- **Bad signal:** a candidate who pastes the problem 15 times can get the same "all tests pass" result as one who solves it in 2 sharp prompts.
- **Cost:** repeated context and needless calls make each assessment more expensive without changing the outcome.
- **Trust:** scores you can't explain get challenged by candidates and ignored by hiring panels.
- **Realism:** the work now includes reviewing AI output and catching regressions. Tests should measure that.

**Evidence:** 🔶 This comes from the problem brief and general industry trends. We haven't interviewed users. A quick check with 2–3 engineers on the team is a good idea if there is time.

---

## 3. Target Users & Personas

| Persona (`proto-persona`) | Goal | Key needs | Pain today |
|---|---|---|---|
| **Admin / Assessment Designer** ("Priya, Eng Manager") | Build a fair, realistic challenge in less than 15 minutes | Challenge text, languages, public/hidden tests, time limit, rubric weights, token budget, bug catalogue | Tools don't model AI usage, and setting up AI-based challenges is ad hoc |
| **Candidate** ("Arjun, mid-level dev") | Show real skill with AI and finish within time and budget | Fast editor, AI chat, clear test feedback, a visible budget, hints | Can't tell how much AI use is "too much", and opaque scores feel unfair |
| **Evaluator / Reviewer** ("Meera, Tech Lead") | Compare candidates quickly and defend the decision | Scorecards with evidence, session replay, integrity flags, export | Has to reconstruct how a solution was produced |

**Jobs-to-be-done (`jobs-to-be-done`):**
- *When I design an assessment, I want* to configure an AI-aware challenge once, *so that* every candidate is measured the same way.
- *When I solve with AI, I want* to see my budget and get feedback right away, *so that* I can prompt deliberately instead of guessing.
- *When I review a candidate, I want* each score backed by evidence, *so that* I can justify my decision quickly.

---

## 4. Strategic Context

- **Hackathon goal:** deliver everything in the **Minimum Scope** in a live demo, then add bonus items for differentiation.
- **How we win:** the scoring is **explainable** (every point is tied to evidence) and the token savings are **measurable** ("context engine saved 47% tokens against a naive baseline"). Both are easy to show and easy for judges to check.
- **Landscape:** current tools (HackerRank, CodeSignal, Codility) are adding AI assistants, 🔶 but as far as we know they don't score prompt quality or token efficiency explicitly. This is our differentiator.
- **Why now:** AI pair-programming is now normal practice, and LLM cost is a line item that grows with every assessment.

---

## 5. Solution Overview

### 5.1 Core loop (the candidate's journey)

```
 Read challenge ──► Prompt AI ──► AI generates code ──► Run public tests
      ▲                                                    │
      │          ┌──── fail: refine prompt / edit ◄────────┤
      │          ▼                                         │ pass
      │      (Prompt Improvement measured)                 ▼
      │                                         Submit ► hidden tests run
      │                                                    │
      │                                     BUG INJECTED (deterministic)
      │                                                    ▼
      └──────────── Debug with AI/manual ──► Run debug tests ──► Resubmit ──► Score
```

### 5.2 Key features by surface

**A. Admin Console**
- Challenge CRUD: title, markdown statement, starter code per language, supported languages (MVP: **Python, JavaScript**)
- Test cases: public (shown) and hidden (secret), each with weight and timeout. Debug test cases: tests that the injected bug breaks, plus regression tests.
- Time limit, token budget (per candidate), per-request token cap, warning thresholds
- Scoring rubric: default 40/10/30/20, with sub-weights an admin can edit (bonus)
- Bug catalogue: 1–3 mutation templates per challenge (see §8)
- AI settings: provider/model, system instruction template, context strategy toggles
- "Launch" creates an invite link or code for each candidate

**B. Candidate Workspace** (single page, 3 panes)
- **Left:** challenge statement, timer, and **token meter** (see 5.3)
- **Centre:** Monaco code editor (AI output gets applied here; manual edits are tracked)
- **Right:** AI chat with an "Apply code" button on each reply, plus prompt-efficiency hints shown inline
- **Bottom:** execution console: test results (pass/fail per test, trimmed diff of expected vs actual), stdout/stderr
- **History drawer:** timeline of prompt revisions and code snapshots (diffs) and test runs
- Autosave every 10 seconds and on each event. Refreshing the browser restores the session.

**C. Evaluator Dashboard**
- Leaderboard table: total score, the 4 component scores, tokens used, % of budget, number of prompts, time taken, integrity flags
- Candidate drill-down: scorecard with an evidence link per sub-score, session replay timeline, token chart
- **Correctness vs efficiency scatter plot** (bonus: cost analytics)
- Reviewer override with a required comment, written to the audit log
- **Export to Excel** (.xlsx): Summary sheet, per-candidate scorecard sheets, token analytics sheet

### 5.3 Token meter (candidate-facing)

```
┌ Token Budget ─────────────────────────────┐
│ ████████████░░░░░░░░  12,400 / 20,000     │  ← colour: green <70%, amber 70–90%, red >90%
│ Remaining: 7,600  ·  Est. ~5 more prompts │
│ Trend ▁▂▂▅▃▂ (per request)                │  ← sparkline, last 10 requests
│ Saved by context engine: 9,850 tokens     │
│ ⚠ Last prompt used 3.1k tokens (2.4× avg) │  ← high-consumption warning
│ 💡 You pasted code the assistant already   │  ← actionable hint
│    sees. Reference it ("fix line 12").    │
└───────────────────────────────────────────┘
```

**Warnings:**
- 70% of budget used: amber state and a banner
- 90%: red state plus a "budget nearly exhausted" modal
- 100%: AI chat locked, but the candidate can still edit code and run tests

**Hints:** a rule-based engine checks each prompt **before it is sent** (with a live token-count preview) and **after the reply arrives**:

| Trigger | Hint |
|---|---|
| Prompt contains a code block that is ≥80% similar to the editor contents | "The assistant already sees your current code. Point to the lines instead of pasting them." |
| Prompt repeats the challenge statement | "The challenge is already in context. Restating it costs ~N tokens." |
| Prompt is very short or vague ("fix it", "doesn't work") | "Name the failing test and what you expected. Specific prompts get it right in fewer turns." |
| More than 3 prompts in 60 seconds without running tests | "Run the tests first so you have concrete feedback to work from." |
| Asking for the whole file again after a small fix | "Ask for only the changed function. A smaller output uses fewer tokens." |
| Prompt token count > per-request cap | Block sending and show the trim suggestion |

---

## 6. Scoring Model (Explainable, /100)

Design principles:
1. **Deterministic first, LLM-judge second.** Everything that can be measured mechanically is.
2. **Every sub-score has an evidence pointer** (a prompt ID, test run ID or diff).
3. **The same inputs always give the same score.** The LLM judge runs at temperature 0, its output is cached per prompt, and it uses a fixed rubric.

### 6.1 Prompt Quality — 40 pts

Scored over all of the candidate's prompts. Each prompt gets a 0–1 score per criterion, the scores are averaged with weights (a prompt that led to a passing run gets 1.5× weight), and the result is scaled to the points below.

| Sub-criterion | Pts | How it's measured | Method |
|---|---|---|---|
| **Clarity & specificity** | 10 | States the goal, inputs/outputs, edge cases and language | LLM judge with a 0–4 anchored rubric + heuristics (length band, has I/O examples) |
| **Constraints & context use** | 10 | Mentions constraints (complexity, signature, no libraries…), refers to failing tests or lines instead of pasting | LLM judge + similarity check against editor and statement |
| **Token efficiency** | 10 | Tokens used relative to the **reference solve cost** set for the challenge, and redundancy ratio | Deterministic: `score = clamp(1 − (tokens_used − ref)/(budget − ref), 0, 1)`, then minus a redundancy penalty |
| **Effectiveness** | 10 | Prompts needed to first green run; share of AI suggestions applied and kept | Deterministic: `1.0` if ≤2 prompts to green, falling linearly to `0.2` at ≥8 |

### 6.2 Prompt Improvement — 10 pts
Measures whether revisions **respond to feedback**. Each pair of consecutive prompts with a test run in between counts as a revision.

| Signal | Pts | Measure |
|---|---|---|
| Feedback incorporation | 5 | The next prompt names the failing test, error or expected value (LLM judge yes/partial/no + keyword match against the test output) |
| Pass-rate gain per revision | 3 | Average Δ(public pass rate) per revision, scaled to 0–3 |
| Convergence | 2 | Prompt token length and redundancy fall (or stay level) over revisions |

Edge case: if the first prompt gives a fully green solution, there is nothing to revise. The candidate gets **full marks (10)** with the explanation "no revision needed". 🔵 Confirm this rule with the team. The alternative is to score improvement from the debug phase instead.

### 6.3 Test Cases — 30 pts
Taken from the **final submission before the bug** (the code that triggered injection, or the last code if the candidate never gets there).
- Public tests: **10 pts** × weighted pass rate
- Hidden tests: **20 pts** × weighted pass rate
- Explanation shows each test as ✅/❌ and its weight. Hidden test **names** appear in the evaluator view only.

### 6.4 Debug Test Cases — 20 pts
Taken from the **final resubmission after injection**.
- Debug tests (the ones the bug breaks): **12 pts** × pass rate
- Regression tests (the original suite still passes): **5 pts** × pass rate
- Debug efficiency: **3 pts**. Starts at full marks; −1 per resubmission after the first fail, −1 if debug tokens > 30% of budget, minimum 0.
- If the candidate never reaches injection, this section scores 0 with the explanation "debug phase not reached".

### 6.5 Scorecard explanation format
```json
{
  "total": 78,
  "components": [
    {"name": "Prompt Quality", "score": 31, "max": 40, "subs": [
      {"name": "Token efficiency", "score": 6.5, "max": 10,
       "reason": "Used 12.4k tokens vs reference 6k; 2 prompts re-pasted full code (redundancy 0.31)",
       "evidence": ["prompt:4", "prompt:6"]}]},
    ...
  ],
  "integrity_flags": ["paste_from_external: 1"]
}
```
The UI shows each reason as a sentence, and each evidence item links into the replay.

### 6.6 Calibration (bonus)
- Ship 3 **reference prompts** per challenge (good, average and poor) with expected judge scores. At startup we check that the judge ranks them in the right order and is within ±0.5 of each expected score. Otherwise we fall back to heuristics only and flag that in the UI.

---

## 7. Token Optimization Engine

Built from the `context-engineering-advisor` principles: *structure over volume*, *retrieve with intent*, *small working contexts*, *compaction*.

### 7.1 Context assembly per AI request
```
[1] System instruction (static, reusable, CACHED)         ~400 tok  ← prompt caching
[2] Challenge brief (static per challenge, CACHED)        ~300 tok
[3] Conversation summary (rolling, ≤200 tok)              ← replaces turns older than last 2
[4] Last 2 turns verbatim                                 
[5] Current code: full file on first call, then UNIFIED DIFF since last AI-seen version
[6] Latest test result: failing tests only, first assertion + trimmed (≤15 lines)
[7] Candidate's new prompt
```

### 7.2 Context-reduction techniques
| # | Technique | MVP? | Saving mechanism |
|---|---|---|---|
| 1 | **Reusable system instructions + challenge brief** marked for provider prompt caching | ✅ | Cached input tokens are cheaper and faster. We count them separately. |
| 2 | **Rolling conversation summary**: once there are more than 2 turns, older turns are compressed into ≤200 tokens by a cheap model (or extractively for the MVP) | ✅ | Context stays roughly flat instead of growing with every turn |
| 3 | **Code diffing**: send only the diff once the assistant has seen the file | ✅ | Large reduction on iterative fixes |
| 4 | **Test output trimming**: failing tests only, truncated tracebacks | ✅ | Avoids dumping logs |
| 5 | **Dedup filter**: strip pasted code that duplicates the editor and replace it with a reference | ✅ | Removes candidate-caused redundancy |
| 6 | **Output shaping**: the system prompt asks for "changed functions only, no explanation unless asked" | ✅ | Cuts output tokens |
| 7 | Adaptive window: scale summary length to the remaining budget | Bonus | |
| 8 | Prompt compression suggestion: "Here's a 40% shorter version of your prompt" | Bonus | |

### 7.3 Accounting
- Per-request record: `input_tokens`, `cached_input_tokens`, `output_tokens`, `naive_baseline_tokens` (what a full-history, full-file request would have cost, computed locally), `saved = baseline − actual`, latency, model, estimated cost.
- Per-candidate totals and per-phase split (solve vs debug).
- Token counts come from the provider's **usage response**, which is authoritative. The live preview before sending uses a local tokenizer estimate (for example `tiktoken`, or chars÷4 as a fallback). 🔶 A local estimate is fine for the preview.

---

## 8. Bug Injection & Debug Phase

**Trigger:** the first submission where **all public tests pass**. Hidden tests are scored at this moment (for §6.3) and the platform then moves to the **Debug phase**.

**Mechanism (reproducible):**
- Each challenge ships a **bug catalogue** of AST or regex mutations that the admin can preview. Examples: off-by-one in a loop bound, `<` changed to `<=`, a dropped edge-case guard, the wrong accumulator initial value.
- The mutation is chosen **deterministically**: `catalogue[hash(candidate_id + challenge_id) % n]`. For the demo, pin it to mutation #1.
- The mutation is applied to the **candidate's own code**. If the target pattern isn't in their code, we use a fallback: replace a helper function the challenge contract requires with a known buggy version. 🔶 For the MVP, the challenge's function signature makes the fallback reliable.
- The mutation is checked at injection time: it must make ≥1 debug test fail. If it doesn't, try the next mutation.
- The candidate sees a banner saying "A regression was introduced into your code. Find and fix it." plus the failing debug tests. They are **not** shown the diff.
- The candidate debugs with the AI (counts toward tokens) or by hand (tracked), then resubmits. The original code before injection is stored for the evaluator.

**Demo challenge (MVP):** *"Merge overlapping intervals"* (Python and JS). Function contract: `merge_intervals(intervals) -> list`. It is short, has good edge cases (empty, touching, nested, unsorted), and mutations are easy to describe (for example, `<=` → `<` breaks touching intervals). 🔶 We may swap it for "Valid parentheses" or an "LRU cache" if a different difficulty is wanted.

---

## 9. System Architecture & Tech Stack

```
┌────────────── Browser (React + Vite + TS) ───────────────┐
│ Admin Console │ Candidate Workspace (Monaco, Chat, Meter)│ Evaluator Dashboard (Recharts)
└───────┬───────────────────────┬──────────────────────────┘
        │ REST + WebSocket (live meter, test results)
┌───────▼──────────────────────────────────────────────────┐
│ FastAPI backend (Python 3.12)                            │
│  ├─ Challenge svc   ├─ Session svc (timer, autosave)     │
│  ├─ AI Gateway ──► Context Engine ──► Provider adapters  │──► Claude API (default) / OpenAI / mock
│  ├─ Token Ledger    ├─ Hint Engine                       │
│  ├─ Execution svc ──► Job queue ──► Sandbox runner       │──► Docker (no-net, cpu/mem/time limits)
│  ├─ Bug Injector    ├─ Scoring Engine (+ LLM judge)      │
│  ├─ Integrity log   └─ Export svc (openpyxl → .xlsx)     │
└───────┬──────────────────────────────────────────────────┘
        ▼
   SQLite (MVP) → Postgres (later)
```

| Layer | Choice | Why |
|---|---|---|
| Frontend | React + Vite + TypeScript, **Monaco editor**, Tailwind, Recharts | Fast to build; Monaco feels like VS Code |
| Backend | **FastAPI** (Python) | Async, simple WebSockets, Python tooling for AST mutation and openpyxl |
| DB | SQLite via SQLModel | No setup for the hackathon |
| AI | Provider-adapter interface. Default **Claude** (`claude-sonnet-5-5` for chat, `claude-haiku-5-5` for summaries and the judge). Also an OpenAI adapter and a **mock provider** for offline demos | Covers the "multiple providers" bonus. The mock protects the demo if the network fails |
| Execution | Docker container per run: `--network none`, 256 MB RAM, 1 CPU, 5 s timeout, read-only FS + tmp. Fallback: subprocess with `resource` limits | Isolated code execution |
| Queue | `asyncio` queue with N workers for the MVP; RQ/Redis is a bonus | Queue-based execution and concurrency |
| Export | `openpyxl` | Native .xlsx with formatting |
| Auth | Role via invite token (admin/candidate/evaluator), no full auth | Hackathon scope |

🔵 Is Docker available on the demo machine? If not, use the subprocess sandbox and say so openly.

---

## 10. Data Model & API

### 10.1 Core entities
```
Challenge(id, title, statement_md, languages[], starter_code{lang:code}, time_limit_s,
          token_budget, per_request_cap, rubric_weights{}, ref_solve_tokens, ai_config{})
TestCase(id, challenge_id, kind[public|hidden|debug|regression], name, input, expected, weight, timeout_ms)
BugTemplate(id, challenge_id, lang, description, mutation{type, pattern, replacement}, target_tests[])
Candidate(id, name, email?, synthetic:bool)
Session(id, candidate_id, challenge_id, lang, status[active|debug|submitted|expired],
        started_at, ends_at, injected_bug_id?, pre_bug_snapshot_id?)
PromptEvent(id, session_id, seq, text, tokens_in, tokens_cached, tokens_out, baseline_tokens,
            model, latency_ms, hints_shown[], created_at)
AIResponse(id, prompt_id, text, code_extracted, applied:bool)
CodeSnapshot(id, session_id, seq, source[ai|manual|inject], code, diff_from_prev)
TestRun(id, session_id, snapshot_id, phase[solve|debug], kind[public|submit], results[], pass_rate)
IntegrityEvent(id, session_id, type[tab_blur|paste_external|large_paste|devtools], detail, at)
Score(session_id, total, components_json, judge_version, overridden_by?, override_note?)
```

### 10.2 Key endpoints
```
POST /api/challenges                      GET /api/challenges/:id
POST /api/challenges/:id/launch  → invite codes
POST /api/sessions (invite code) → session
GET  /api/sessions/:id                    (restore after refresh)
PUT  /api/sessions/:id/code               (autosave → CodeSnapshot)
POST /api/sessions/:id/prompt             (→ AI gateway; returns reply + token record + hints)
POST /api/sessions/:id/hint-preview       (pre-send token estimate + hints)
POST /api/sessions/:id/run                (public tests)
POST /api/sessions/:id/submit             (hidden tests → maybe inject bug)
POST /api/sessions/:id/integrity          (client events)
GET  /api/sessions/:id/score              (computes & caches)
GET  /api/evaluator/challenges/:id/candidates
POST /api/evaluator/sessions/:id/override
GET  /api/export/challenges/:id.xlsx
WS   /ws/sessions/:id                     (timer, token meter, run results)
```

---

## 11. User Story Map & Release Slices

**Backbone (`user-story-mapping`):**

| Configure challenge | Start session | Prompt & generate | Run & refine | Debug injected bug | Score & review | Export |
|---|---|---|---|---|---|---|
| **R1 — MVP (demo must work)** | | | | | | |
| Create challenge, tests, budget, time (form + seed JSON) | Join via invite, timer starts | Chat → code → Apply to editor | Run public tests, see results | Auto-inject on first green, show failing debug tests | 4-component score + reasons | .xlsx with 5 candidates |
| Pick languages (Py/JS) | Autosave + restore | Token meter, 70/90% warnings | Prompt/code history timeline | Resubmit → debug + regression tests | Evaluator table + drill-down | Token analytics sheet |
| | | Context engine (cache, summary, diff, trim) + "saved" counter | Submit → hidden tests | | Integrity log list | |
| | | Rule-based efficiency hints | | | 5 synthetic candidates seeded | |
| **R2 — Bonus (if time)** | | | | | | |
| Editable rubric sub-weights | | Provider switch (Claude/OpenAI/mock) | Queue workers + concurrency test | Bug catalogue preview | Correctness-vs-efficiency scatter, cost $ | Per-candidate PDF |
| Bug catalogue editor | | Prompt compression suggestion | Auto-recovery of crashed runs | | Judge calibration check | |
| | | Adaptive context window | | | Reviewer override + note | |
| **R3 — Later** | SSO, proctoring | Multi-file projects | More languages | Multiple bugs | Cohort analytics | ATS integration |

**Walking skeleton (build first, end to end, rough):** hard-coded challenge → chat with the mock AI → Apply → run 1 test in subprocess → a fake score → table. Then replace each piece with the real one.

---

## 12. Key User Stories (Gherkin)

**US-1 Configure & launch a challenge**
*As an* admin, *I want to* define a challenge with tests, time limit and token budget, *so that* candidates are assessed consistently.
```gherkin
Scenario: Admin launches a challenge
  Given I am on the Admin Console
  When I create "Merge Intervals" with languages [Python, JavaScript], 3 public tests, 5 hidden tests,
       a 30-minute limit and a 20,000 token budget
  And I click "Launch"
  Then an invite code is generated
  And candidates joining with that code see the statement, starter code and a 30:00 timer
```

**US-2 Prompt-driven code generation**
*As a* candidate, *I want to* ask the AI for code and apply it to my editor, *so that* I can iterate quickly.
```gherkin
Scenario: Generate and apply code
  Given my session is active with budget remaining
  When I send a prompt describing the function
  Then the AI reply appears with a code block and an "Apply" button
  And the token meter updates with this request's tokens within 1 second of the reply
  When I click "Apply"
  Then the editor contains the code and a CodeSnapshot with source "ai" is stored
```

**US-3 Token warnings & hints**
```gherkin
Scenario: High consumption warning
  Given I have used 69% of my token budget
  When my next request takes usage above 70%
  Then the meter turns amber and a warning banner shows remaining tokens and estimated prompts left

Scenario: Redundant paste hint
  Given my editor contains my current solution
  When I type a prompt that pastes that same code
  Then before I send it, I see a hint that the assistant already sees my code, with the tokens I'd save
```

**US-4 Bug injection & debugging**
```gherkin
Scenario: Bug injected after first success
  Given all public tests pass on my code
  When I click "Submit"
  Then hidden tests run and are recorded for scoring
  And a deterministic mutation is applied to my code
  And I see "A regression was introduced" with the failing debug tests
  When I fix the bug and resubmit
  Then debug and regression tests run and my Debug score is computed
```

**US-5 Explainable score**
```gherkin
Scenario: Evaluator views scorecard
  Given a candidate has finished
  When I open their scorecard
  Then I see a total out of 100 split into Prompt Quality /40, Prompt Improvement /10,
       Test Cases /30 and Debug Test Cases /20
  And every sub-score shows a plain-language reason and links to the prompt, run or diff it is based on
```

**US-6 Export**
```gherkin
Scenario: Export scorecards
  Given five candidates have scores for the challenge
  When I click "Export to Excel"
  Then an .xlsx downloads with sheets Summary, Scorecards and Token Analytics
  And the Summary contains one row per candidate with total, the 4 components, tokens used, % budget and tokens saved
```

**US-7 Context reduction is visible**
```gherkin
Scenario: Show savings
  Given I have made at least 3 AI requests
  Then the meter shows "Saved by context engine: N tokens"
  And the evaluator view shows actual vs naive-baseline tokens per request
```

---

## 13. Synthetic Candidates & Export

Five synthetic candidates are produced by **replaying scripted sessions through the real pipeline** (real execution, real scoring; AI replies can come from recorded fixtures so results are deterministic). This shows the scoring tells different behaviours apart:

| # | Persona | Behaviour script | Expected outcome |
|---|---|---|---|
| 1 | **Efficient Expert** | 2 precise prompts, green fast, fixes bug in 1 prompt referencing the failing test | ~90+, low tokens |
| 2 | **Over-Prompter** | 9 vague prompts, re-pastes full code each time, eventually green, fixes bug | ~60, high tokens, many hints triggered |
| 3 | **Manual Coder** | 1 prompt, then mostly manual edits, fixes bug by hand | high Tests/Debug, mid Prompt Quality |
| 4 | **Struggling Debugger** | Gets green, can't fix the injected bug | strong Tests, low Debug |
| 5 | **Budget Burner** | Exhausts the budget before green; AI locked | low overall, a clear example of the warnings |

**Excel export (openpyxl):**
- **Summary**: candidate, total, PQ, PI, Tests, Debug, tokens used, % of budget, tokens saved, prompts, time, flags. Conditional formatting on scores.
- **Scorecards**: one block per candidate with sub-scores and reasons
- **Token Analytics**: one row per request (candidate, seq, phase, in/cached/out, baseline, saved, est. cost) plus a native Excel chart
- **Integrity Log**: events per candidate

---

## 14. Demo Script (Storyboard)

Six frames, ~6–7 minutes (`storyboard`):

1. **The problem (30 s):** "Two candidates both passed all tests. One used 2 prompts and the other used 15 and three times the tokens. Today's tools can't tell them apart."
2. **Admin (60 s):** open the pre-seeded *Merge Intervals* challenge, show tests, budget, time and bug catalogue, then click Launch.
3. **Candidate solves (2 min):** a vague first prompt triggers a hint. A refined prompt generates code → Apply → Run, where 1 public test fails on touching intervals. The candidate's revised prompt names the failing test, and everything goes green. The meter, trend and "saved" counter are visible throughout.
4. **Bug injection (90 s):** Submit runs the hidden tests, then the regression banner appears. The candidate debugs with one targeted prompt and resubmits. A deliberately heavy prompt takes usage over 70% and the amber warning shows.
5. **Score (60 s):** open the scorecard, 84/100, and click a reason ("Prompt 3 referenced failing test → +feedback incorporation") to jump to the evidence.
6. **Evaluator + export (60 s):** the 5-candidate leaderboard, the correctness-vs-tokens scatter, and **Export to Excel** opened live. Close with "Context engine saved X% tokens across all sessions."

**Demo safety net:** mock AI provider with recorded replies (a single toggle), pre-seeded DB, bug mutation pinned to #1.

---

## 15. Success Metrics

| Metric | Target for demo |
|---|---|
| Every Minimum Scope item works live | 100% (checklist in §20) |
| Token saving of the context engine against the naive baseline on a 6-turn session | ≥ 40% 🔶 |
| Score determinism: re-scoring the same session | identical total |
| Score separation across the 5 synthetic personas | ranks in expected order; spread ≥ 30 points |
| AI reply → meter update latency | < 1 s after reply |
| Test run turnaround | < 3 s per run |
| Admin creates a new challenge from scratch | < 10 min |

---

## 16. Out of Scope (for the hackathon)
- Real authentication/SSO, payments, multi-tenant orgs
- Webcam/screen proctoring (we log browser integrity events only)
- Multi-file projects, languages other than Python/JS
- Live human interviewer mode
- Production-grade sandbox hardening (gVisor/Firecracker). We say this openly in the demo.

---

## 17. Risks & Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| LLM API latency or outage during demo | Demo fails | Mock provider with recorded replies; one toggle |
| LLM-judge scores vary | Unexplainable scores | temp 0, cache per prompt hash, heuristic floor, calibration check |
| Bug mutation doesn't apply to the candidate's code | Debug phase breaks | Check at injection time; fallback mutations; pin for demo |
| Docker not available | No isolation | Subprocess with rlimits + timeout; state the limitation |
| Candidates game the prompt-quality judge ("write a detailed, specific prompt") | Inflated PQ | Judge scores against the actual test feedback and outcome; effectiveness and efficiency are deterministic |
| Scope creep | Miss Minimum Scope | Walking skeleton first; R2 only after the R1 checklist is green |
| Token counting mismatch | Meter feels wrong | Use the provider's usage numbers; label pre-send counts as "estimate" |

---

## 18. Build Plan

🔶 Assumes a team of 3–4 and roughly 24–36 hours. 🔵 Confirm team size and deadline.

| Phase | Hours | Workstream A (Frontend) | Workstream B (Backend/AI) | Workstream C (Exec/Scoring/Data) |
|---|---|---|---|---|
| 0. Skeleton | 0–4 | Vite app, 3-pane layout, Monaco | FastAPI, SQLite models, mock AI | Subprocess runner, 1 test end to end |
| 1. Core loop | 4–12 | Chat + Apply, test console, history | Claude adapter, context engine v1 (cache + diff + trim) | Test harness Py/JS, Docker runner, submit/hidden |
| 2. Differentiators | 12–20 | Token meter, warnings, hints UI | Token ledger + baseline, summaries, hint engine | Bug injector, scoring engine + explanations |
| 3. Evaluator | 20–28 | Dashboard, drill-down, scatter | Integrity events, admin CRUD | Synthetic replay, Excel export |
| 4. Polish | 28–36 | Demo flow polish | Provider switch (bonus) | Calibration, concurrency test (bonus), rehearse |

**Suggested repo layout**
```
/frontend   (React app: admin/, workspace/, evaluator/)
/backend
  app/api, app/services/{ai,context,tokens,hints,exec,inject,scoring,export}
  app/providers/{claude,openai,mock}.py
  seeds/{challenge_merge_intervals.json, synthetic_sessions/*.json}
/sandbox    (Dockerfiles for python & node runners, test harness)
/docs       (this file, demo script)
```

---

## 19. Open Questions & Assumptions

🔵 **Open Questions**
1. Team size, skills and hackathon deadline? (This changes §18.)
2. Which AI provider/API keys do we have? Is Claude the default?
3. Is Docker available on the demo machine?
4. Prompt Improvement when the first prompt is already green: full marks, or measure in the debug phase?
5. Should manual coding (without AI) be penalised, or only reflected in lower Prompt Quality evidence? (Proposal: no penalty. PQ is scored on the prompts that exist, with a minimum number of prompts required.)
6. Do we show the candidate their score at the end, or only the evaluator?
7. Is the product name "PromptForge" OK?

🔶 **Assumptions**
- Python and JavaScript are enough to meet "supported languages".
- Single-function challenges (not multi-file) are enough for the demo.
- A rule-based hint engine plus an LLM judge are acceptable as "explainable".
- Synthetic candidates may use recorded AI replies for determinism.
- A ≥40% token saving is achievable with caching + summary + diffs on a 6-turn session.

---

## 20. Requirements Traceability

| Brief requirement | Where addressed |
|---|---|
| Admin setup: statements, languages, tests, time, rubric, budgets | §5.2A, §10, US-1 |
| Candidate workspace: chat, code, execution feedback, revision history | §5.2B, US-2 |
| Prompt → test → iterate → bug injection → debug | §5.1, §8, US-4 |
| Public/hidden tests + explainable score (PQ 40 / PI 10 / TC 30 / DTC 20) | §6, US-5 |
| Token engine: per-request & per-candidate tracking, concise history, summaries, reusable system instructions | §7 |
| Visual token meter: remaining budget, trend, warnings, hints | §5.3, US-3 |
| Timed sessions, autosave, isolated execution, integrity logs, evaluator review, exportable scorecards | §5.2, §9, §13 |
| **Min scope:** configure & launch one challenge | US-1, Demo frame 2 |
| **Min scope:** inject reproducible bug, debug, resubmit | §8, Demo frame 4 |
| **Min scope:** score /100 with breakdown | §6, Demo frame 5 |
| **Min scope:** token tracking + ≥1 context-reduction technique + meter, warning, guidance | §7, §5.3, Demo frames 3–4 |
| **Min scope:** 5 synthetic candidates + Excel export | §13, Demo frame 6 |
| Bonus: configurable budgets, cost analytics | §5.2C scatter, §7.3 cost |
| Bonus: adaptive context, compression suggestions, multiple providers | §7.2 #7–8, §9 adapters |
| Bonus: calibrated rubric, concurrency, queue, auto-recovery | §6.6, §9 queue, R2 |

---

### Self-assessment (from `prd-development`)
- **Strongest section:** Scoring model (§6). It is concrete, deterministic-first, and every point traces to evidence.
- **Weakest section:** Evidence (§2), because there's no user validation yet, and the Build Plan (§18), which depends on team size.
- **Top assumptions to check first:** Docker availability, the API provider and key, and the ≥40% token-saving target (build the baseline calculator early and measure).
- **Recommended next step:** answer the Open Questions in §19, then build the **walking skeleton** (§11) before anything else.
