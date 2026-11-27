import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { CodeEditor } from "../components/CodeEditor";
import { Markdown } from "../components/Markdown";
import { Logo, ThemeToggle, useToast } from "../components/Shell";
import { TokenMeter } from "../components/TokenMeter";
import { ApiError, auth, candidateApi } from "../lib/api";
import { clock, n, short, timeOfDay } from "../lib/format";
import type { CandidateState, HintPreview, PromptView, RunView, TestResult } from "../lib/types";

type LeftTab = "brief" | "history";

export function Workspace({ sessionId }: { sessionId: string }) {
  const api = useMemo(() => candidateApi(sessionId), [sessionId]);
  const [state, setState] = useState<CandidateState | null>(null);
  const [code, setCode] = useState("");
  const [prompt, setPrompt] = useState("");
  const [preview, setPreview] = useState<HintPreview | null>(null);
  const [busy, setBusy] = useState<null | "prompt" | "run" | "submit" | "finish">(null);
  const [saved, setSaved] = useState<"saved" | "saving" | "dirty">("saved");
  const [tab, setTab] = useState<LeftTab>("brief");
  const [lastRun, setLastRun] = useState<RunView | null>(null);
  const [fatal, setFatal] = useState<string | null>(null);
  const [final, setFinal] = useState<Awaited<ReturnType<typeof api.finish>> | null>(null);
  const [now, setNow] = useState(() => Date.now() / 1000);
  const [toast, showToast] = useToast();
  const skew = useRef(0);
  const chatEnd = useRef<HTMLDivElement>(null);
  const lastAiCode = useRef<string>("");

  const load = useCallback(async () => {
    try {
      const s = await api.state();
      skew.current = s.session.server_now - Date.now() / 1000;
      setState(s);
      setCode(s.session.code);
      setLastRun(s.runs.at(-1) ?? null);
    } catch (e) {
      setFatal(e instanceof ApiError ? e.message : "Could not load this session.");
    }
  }, [api]);

  useEffect(() => {
    if (!auth.session(sessionId)) setFatal("This session belongs to another browser tab. Join again from the invite page.");
    else void load();
  }, [load, sessionId]);

  // Timer (server-aligned), autosave and integrity signals.
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now() / 1000 + skew.current), 1000);
    return () => clearInterval(t);
  }, []);
  useEffect(() => {
    if (!state || state.session.status !== "active" || code === state.session.code) return;
    setSaved("dirty");
    const t = setTimeout(async () => {
      setSaved("saving");
      try {
        await api.save(code);
        setState((s) => (s ? { ...s, session: { ...s.session, code } } : s));
        setSaved("saved");
      } catch { setSaved("dirty"); }
    }, 1200);
    return () => clearTimeout(t);
  }, [code, state, api]);
  useEffect(() => {
    let left = 0;
    const blur = () => { left = Date.now(); };
    const focus = () => { if (left) void api.integrity("tab_blur", `left the tab for ${Math.round((Date.now() - left) / 1000)}s`); left = 0; };
    window.addEventListener("blur", blur);
    window.addEventListener("focus", focus);
    return () => { window.removeEventListener("blur", blur); window.removeEventListener("focus", focus); };
  }, [api]);

  // Live pre-send estimate and hints (debounced; spends no tokens).
  useEffect(() => {
    if (!prompt.trim()) { setPreview(null); return; }
    const t = setTimeout(() => api.preview(prompt, code).then(setPreview).catch(() => undefined), 450);
    return () => clearTimeout(t);
  }, [prompt, code, api]);

  useEffect(() => { chatEnd.current?.scrollIntoView({ behavior: "smooth", block: "end" }); }, [state?.prompts.length, busy]);

  const remaining = state ? state.session.ends_at - now : 0;
  const expired = !!state && state.session.status === "active" && remaining <= 0;
  useEffect(() => { if (expired && !final && busy !== "finish") void doFinish(); }, [expired]); // eslint-disable-line react-hooks/exhaustive-deps

  if (fatal) return <div className="page"><div className="banner banner--bad">{fatal} <a href="#/join">Go to the invite page</a></div></div>;
  if (!state) return <div className="ws-loading"><span className="spinner" /> Loading workspace…</div>;

  const { session, challenge, meter } = state;
  const active = session.status === "active" && !expired;
  const phase = session.phase;
  const blocked = !!preview?.blocked;

  async function sendPrompt() {
    if (!prompt.trim() || !active) return;
    setBusy("prompt");
    try {
      const r = await api.prompt(prompt, code);
      setState((s) => (s ? { ...s, prompts: [...s.prompts, r.prompt], meter: r.meter } : s));
      setPrompt("");
      setPreview(null);
    } catch (e) {
      showToast(e instanceof ApiError ? e.message : "The assistant did not answer.");
    } finally { setBusy(null); }
  }

  async function apply(p: PromptView) {
    try {
      const r = await api.apply(p.seq);
      lastAiCode.current = r.code;
      setCode(r.code);
      setState((s) => (s ? { ...s, session: { ...s.session, code: r.code }, prompts: s.prompts.map((x) => (x.seq === p.seq ? { ...x, applied: 1 } : x)) } : s));
      showToast("Code applied to the editor.");
    } catch (e) { showToast(e instanceof ApiError ? e.message : "Could not apply the code."); }
  }

  async function run() {
    setBusy("run");
    try {
      const r = await api.run(code);
      setLastRun(r.run);
      setState((s) => (s ? { ...s, runs: [...s.runs, r.run] } : s));
    } catch (e) { showToast(e instanceof ApiError ? e.message : "The run failed."); }
    finally { setBusy(null); }
  }

  async function submit() {
    setBusy("submit");
    try {
      const r = await api.submit(code);
      setLastRun(r.run);
      showToast(r.message);
      if (r.injected && r.code) { setCode(r.code); await load(); }
      else setState((s) => (s ? { ...s, runs: [...s.runs, r.run] } : s));
    } catch (e) { showToast(e instanceof ApiError ? e.message : "Submission failed."); }
    finally { setBusy(null); }
  }

  async function doFinish() {
    setBusy("finish");
    try {
      setFinal(await api.finish());
      await load();
    } catch (e) { showToast(e instanceof ApiError ? e.message : "Could not finish."); }
    finally { setBusy(null); }
  }

  const onPaste = (text: string) => {
    if (text.length > 200 && text.trim() !== lastAiCode.current.trim()) void api.integrity("paste_external", `pasted ${text.length} characters not produced by the assistant`);
  };

  const timeClass = remaining < 120 ? "is-bad" : remaining < 300 ? "is-warn" : "";

  return (
    <div className="ws">
      <header className="ws__top">
        <Logo />
        <div className="ws__title">
          <span className="ws__name">{challenge.title}</span>
          <span className={`chip ${phase === "debug" ? "chip--bad" : phase === "done" ? "chip--ok" : "chip--accent"}`}>
            {phase === "solve" ? "Solve" : phase === "debug" ? "Debug the regression" : "Submitted"}
          </span>
          <span className="chip">{session.lang === "python" ? "Python" : "JavaScript"}</span>
          <span className="small muted">{saved === "saved" ? "Saved" : saved === "saving" ? "Saving…" : "Unsaved changes"}</span>
        </div>
        <span className="spacer" />
        <span className={`ws__timer tnum ${timeClass}`} aria-label="Time left">{active ? clock(remaining) : "00:00"}</span>
        <button className="btn" onClick={run} disabled={!active || !!busy}>{busy === "run" ? <span className="spinner" /> : <PlayIcon />}Run tests</button>
        <button className="btn btn--primary" onClick={submit} disabled={!active || !!busy}>{busy === "submit" ? <span className="spinner" /> : null}{phase === "debug" ? "Resubmit fix" : "Submit"}</button>
        <button className="btn" onClick={() => { if (confirmFinish()) void doFinish(); }} disabled={!active || !!busy}>Finish</button>
        <ThemeToggle />
      </header>

      {final || session.status === "completed" ? (
        <FinishedPanel final={final} sessionId={session.id} />
      ) : null}

      <div className="ws__body">
        {/* ------------------------------------------------ left: brief, tests, meter */}
        <aside className="ws__left">
          <div className="tabs" role="tablist">
            <button role="tab" aria-selected={tab === "brief"} onClick={() => setTab("brief")}>Brief</button>
            <button role="tab" aria-selected={tab === "history"} onClick={() => setTab("history")}>History <span className="muted">{state.prompts.length + state.runs.length}</span></button>
          </div>
          <div className="ws__scroll">
            {tab === "brief" ? (
              <div className="stack-4">
                {state.debug && (
                  <div className="banner banner--bad stack-2" role="alert">
                    <div><b>Regression planted.</b> {state.debug.message}</div>
                    <ul className="test-list">
                      {state.debug.failing_tests.map((t) => <li key={t.name}><code>{t.name}</code><span className="muted small">{t.description}</span></li>)}
                    </ul>
                  </div>
                )}
                <Markdown text={challenge.statement_md} />
                <div>
                  <h3 className="ws__h">Public tests</h3>
                  <ul className="test-list">
                    {challenge.public_tests.map((t) => (
                      <li key={t.name}>
                        <code>{t.name}</code>
                        <span className="mono small">{short(t.args[0], 60)} → {short(t.expected, 40)}</span>
                      </li>
                    ))}
                  </ul>
                  <p className="small muted">Plus {challenge.hidden_count} hidden tests run on submit.</p>
                </div>
              </div>
            ) : (
              <History state={state} />
            )}
          </div>
          <TokenMeter meter={meter} preview={preview} />
        </aside>

        {/* ------------------------------------------------ centre: editor + console */}
        <section className="ws__centre">
          <div className="ws__editor">
            <CodeEditor value={code} lang={session.lang} readOnly={!active} onChange={setCode} onPaste={onPaste} />
          </div>
          <Console run={lastRun} phase={phase} />
        </section>

        {/* ------------------------------------------------ right: assistant */}
        <section className="ws__chat" aria-label="AI assistant">
          <div className="chat__head">
            <span className="chat__dot" /> Assistant
            <span className="spacer" />
            <span className="chip" title="AI provider">{state.provider === "mock" ? "Offline model" : "Claude"}</span>
          </div>
          <div className="chat__log">
            {state.prompts.length === 0 && (
              <div className="chat__empty">
                <p><b>Prompt the assistant to write the function.</b></p>
                <p className="small muted">It already sees the brief and your current code. Say what you need, the edge cases and the constraints. Every token counts.</p>
              </div>
            )}
            {state.prompts.map((p) => <Turn key={p.seq} p={p} onApply={() => apply(p)} canApply={active} current={code} />)}
            {busy === "prompt" && <div className="msg msg--ai"><span className="typing"><i /><i /><i /></span></div>}
            <div ref={chatEnd} />
          </div>
          <div className="composer">
            {preview?.hints.length ? (
              <ul className="hints">
                {preview.hints.map((h) => (
                  <li key={h.code} className={`hint hint--${h.severity}`}>
                    {h.message}{h.est_saving > 0 && <span className="hint__save"> Saves about {n(h.est_saving)} tokens.</span>}
                  </li>
                ))}
              </ul>
            ) : null}
            <label htmlFor="pf-prompt" className="sr-only">Prompt</label>
            <textarea
              id="pf-prompt"
              className="composer__input"
              placeholder={meter.locked ? "The token budget is used up. You can still edit, run and submit." : phase === "debug" ? "Describe the failing test and what you expect…" : "Ask for code: what it does, edge cases, constraints…"}
              value={prompt}
              disabled={!active || meter.locked}
              onChange={(e) => setPrompt(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); void sendPrompt(); } }}
            />
            <div className="composer__foot">
              <span className="small muted tnum">
                {preview ? <>≈ {n(preview.est_tokens)} prompt · {n(preview.est_context_tokens)} with context</> : "Ctrl+Enter to send"}
              </span>
              <span className="spacer" />
              <button className="btn btn--primary btn--sm" onClick={sendPrompt} disabled={!active || meter.locked || !prompt.trim() || blocked || busy === "prompt"}>
                {busy === "prompt" ? <span className="spinner" /> : null}Send
              </button>
            </div>
          </div>
        </section>
      </div>
      {toast}
    </div>
  );
}

function confirmFinish(): boolean {
  return window.confirm("Finish now? Your current code is evaluated and the session closes.");
}

function PlayIcon() {
  return <svg viewBox="0 0 16 16" aria-hidden="true"><path d="M5 3.5v9l7-4.5z" fill="currentColor" /></svg>;
}

function Turn({ p, onApply, canApply, current }: { p: PromptView; onApply: () => void; canApply: boolean; current: string }) {
  const parts = splitReply(p.reply);
  const isCurrent = !!p.code && p.code.trim() === current.trim();
  return (
    <div className="turn">
      <div className="msg msg--me">
        <div className="msg__text">{p.text.length > 600 ? `${p.text.slice(0, 600)}…` : p.text}</div>
        {p.hints.filter((h) => h.severity !== "info" || h.code === "vague").length > 0 && (
          <div className="msg__flags">{p.hints.map((h) => <span key={h.code} className={`chip ${h.severity === "warn" ? "chip--warn" : "chip--info"}`}>{h.code.replace(/_/g, " ")}</span>)}</div>
        )}
      </div>
      <div className="msg msg--ai">
        {parts.map((part, i) => part.code !== undefined ? (
          <div key={i} className="code-block">
            <div className="code-block__bar">
              <span className="small muted">{p.code ? `${p.code.split("\n").length} lines` : "code"}</span>
              <span className="spacer" />
              {p.code && (isCurrent ? <span className="chip chip--ok">In editor</span> :
                <button className="btn btn--sm btn--primary" onClick={onApply} disabled={!canApply}>Apply to editor</button>)}
            </div>
            <pre><code>{part.code}</code></pre>
          </div>
        ) : <p key={i} className="msg__text">{part.text}</p>)}
        <div className="msg__meta tnum">
          <span title="Uncached input tokens">in {n(p.tokens_in)}</span>
          {p.tokens_cached > 0 && <span title="Cached input tokens (count 10%)">cached {n(p.tokens_cached)}</span>}
          <span title="Output tokens">out {n(p.tokens_out)}</span>
          <span className="msg__saved" title={`Naive client would have sent ${n(p.baseline_tokens)}`}>saved {n(p.saved_tokens)}</span>
          <span title="How your code was sent">code: {p.context_parts.code_mode}</span>
        </div>
      </div>
    </div>
  );
}

function splitReply(text: string): { text?: string; code?: string }[] {
  const out: { text?: string; code?: string }[] = [];
  const re = /```[a-zA-Z0-9_+-]*\n([\s\S]*?)```/g;
  let last = 0;
  let m: RegExpExecArray | null;
  while ((m = re.exec(text))) {
    const before = text.slice(last, m.index).trim();
    if (before) out.push({ text: before });
    out.push({ code: (m[1] ?? "").replace(/\n$/, "") });
    last = m.index + m[0].length;
  }
  const rest = text.slice(last).trim();
  if (rest) out.push({ text: rest });
  return out;
}

function Console({ run, phase }: { run: RunView | null; phase: string }) {
  if (!run) return <div className="console"><div className="console__empty small muted">Run the tests to see results here.</div></div>;
  const pass = run.results.filter((r) => r.passed).length;
  return (
    <div className="console" aria-live="polite">
      <div className="console__head">
        <b>{run.kind === "submit" ? "Submission" : run.kind === "inject" ? "After the regression" : run.kind === "final" ? "Final evaluation" : "Test run"}</b>
        <span className={`chip ${pass === run.results.length ? "chip--ok" : "chip--bad"}`}>{pass} / {run.results.length} passed</span>
        {run.hidden_summary && <span className="chip">hidden {run.hidden_summary.passed} / {run.hidden_summary.total}</span>}
        <span className="spacer" />
        <span className="small muted">{timeOfDay(run.created_at)} · {phase}</span>
      </div>
      {run.error && <div className="banner banner--bad small mono">{run.error}</div>}
      <ul className="results">
        {run.results.map((r) => <ResultRow key={r.name} r={r} />)}
      </ul>
    </div>
  );
}

/** Same compact JSON style for expected and actual values (Python's json.dumps adds spaces). */
function compact(raw: string | null): string {
  if (raw === null) return "nothing";
  try { return short(JSON.parse(raw), 60); } catch { return raw; }
}

function ResultRow({ r }: { r: TestResult }) {
  return (
    <li className={`result ${r.passed ? "is-pass" : "is-fail"}`}>
      <span className="result__icon" aria-hidden="true">{r.passed ? "✓" : "✕"}</span>
      <code className="result__name">{r.name}</code>
      {r.kind === "debug" && <span className="chip chip--bad">debug</span>}
      <span className="result__detail mono small">
        {r.passed ? short(r.args[0], 48) : r.error ? r.error : <>expected {short(r.expected, 40)}, got {compact(r.got)}</>}
      </span>
    </li>
  );
}

function History({ state }: { state: CandidateState }) {
  type Ev = { t: number; kind: "prompt" | "run"; p?: PromptView; r?: RunView };
  const events: Ev[] = [
    ...state.prompts.map((p): Ev => ({ t: p.created_at, kind: "prompt", p })),
    ...state.runs.map((r): Ev => ({ t: r.created_at, kind: "run", r })),
  ].sort((a, b) => a.t - b.t);
  if (!events.length) return <p className="small muted">Your prompts, runs and code changes appear here as you work.</p>;
  return (
    <ol className="timeline">
      {events.map((e, i) => e.kind === "prompt" && e.p ? (
        <li key={i} className="tl tl--prompt">
          <span className="tl__dot" />
          <div><b>Prompt {e.p.seq}</b> <span className="muted small">{timeOfDay(e.t)} · {n(e.p.total_tokens)} tokens{e.p.applied ? " · applied" : ""}</span></div>
          <div className="small">{short(e.p.text, 140)}</div>
        </li>
      ) : e.r ? (
        <li key={i} className="tl tl--run">
          <span className={`tl__dot ${e.r.results.every((x) => x.passed) ? "is-ok" : "is-bad"}`} />
          <div><b>{e.r.kind === "inject" ? "Regression planted" : e.r.kind === "submit" ? "Submitted" : e.r.kind === "final" ? "Final evaluation" : "Ran tests"}</b> <span className="muted small">{timeOfDay(e.t)}</span></div>
          <div className="small muted">{e.r.results.filter((x) => x.passed).length}/{e.r.results.length} visible passed{e.r.hidden_summary ? `, hidden ${e.r.hidden_summary.passed}/${e.r.hidden_summary.total}` : ""}</div>
        </li>
      ) : null)}
      <li className="tl"><span className="tl__dot" /><div className="small muted">{state.snapshots.length} code snapshots autosaved</div></li>
    </ol>
  );
}

function FinishedPanel({ final, sessionId }: { final: { total: number; components: { name: string; score: number; max: number }[] } | null; sessionId: string }) {
  return (
    <div className="finished">
      <div className="finished__inner card">
        <div>
          <p className="small muted">Assessment complete</p>
          <h2>{final ? <>Your score: <span className="tnum">{final.total}</span> / 100</> : "This session has ended"}</h2>
          {final && (
            <div className="finished__comps">
              {final.components.map((c) => (
                <div key={c.name}><span className="small muted">{c.name}</span><b className="tnum">{c.score} / {c.max}</b></div>
              ))}
            </div>
          )}
        </div>
        <div className="row">
          <a className="btn" href={`#/evaluator/session/${sessionId}`}>See the full scorecard</a>
          <a className="btn btn--primary" href="#/join">Start another session</a>
        </div>
      </div>
    </div>
  );
}
