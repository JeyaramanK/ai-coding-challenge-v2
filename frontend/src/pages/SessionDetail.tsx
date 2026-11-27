import { useEffect, useState } from "react";
import { CodeEditor } from "../components/CodeEditor";
import { TopBar, useToast } from "../components/Shell";
import { adminApi, ApiError } from "../lib/api";
import { duration, n, pct, score, short, timeOfDay } from "../lib/format";
import type { SessionDetail as Detail } from "../lib/types";

export function SessionDetail({ sessionId }: { sessionId: string }) {
  const [d, setD] = useState<Detail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [codeTab, setCodeTab] = useState<"final" | "pre" | "bug">("final");
  const [ovTotal, setOvTotal] = useState("");
  const [ovNote, setOvNote] = useState("");
  const [toast, showToast] = useToast();

  const load = () => adminApi.detail(sessionId).then(setD).catch((e) => setError(e instanceof ApiError ? e.message : String(e)));
  useEffect(() => { void load(); }, [sessionId]); // eslint-disable-line react-hooks/exhaustive-deps

  const jump = (ev: string) => {
    const el = document.getElementById(ev.replace(":", "-"));
    if (el) { el.scrollIntoView({ behavior: "smooth", block: "center" }); el.classList.add("flash"); setTimeout(() => el.classList.remove("flash"), 1600); }
  };

  const submitOverride = async (e: React.FormEvent) => {
    e.preventDefault();
    const total = Number(ovTotal);
    if (!(total >= 0 && total <= 100) || ovNote.trim().length < 5) return showToast("Enter a total from 0 to 100 and a note of at least 5 characters.");
    try { await adminApi.override(sessionId, total, ovNote); showToast("Override saved and logged."); setOvTotal(""); setOvNote(""); void load(); }
    catch (err) { showToast(err instanceof ApiError ? err.message : "Override failed."); }
  };

  if (error) return <><TopBar active="evaluator" /><main className="page"><div className="banner banner--bad">{error}</div></main></>;
  if (!d) return <><TopBar active="evaluator" /><main className="page"><div className="skeleton" style={{ height: 400 }} /></main></>;

  const s = d.summary, card = d.score;
  const maxTok = Math.max(1, ...d.prompts.map((p) => p.baseline_tokens));
  return (
    <>
      <TopBar active="evaluator" />
      <main className="page">
        <p className="crumbs"><a href={`#/evaluator/${d.challenge.id}`}>Scorecards</a> / {d.challenge.title}</p>
        <div className="page-head">
          <div>
            <h1>{s.candidate_name}</h1>
            <p>{s.persona ? `${s.persona} · ` : ""}{s.lang === "python" ? "Python" : "JavaScript"} · {duration(s.duration_s)} · {s.prompts} prompts · {n(s.tokens_used)} tokens ({pct(s.tokens_used / d.challenge.token_budget)} of budget)</p>
          </div>
          <span className="spacer" />
          <div className="total-badge">
            <span className="small muted">{d.override ? "Overridden total" : "Total"}</span>
            <span className="total-badge__num tnum">{score(s.total)}<small> / 100</small></span>
            {d.override && <span className="small muted">computed {score(d.override.previous)}</span>}
          </div>
        </div>

        {!card ? <div className="banner banner--info">This session is still running. The scorecard appears when it finishes.</div> : (
          <div className="comp-grid">
            {card.components.map((c) => (
              <section key={c.key} className="card card-pad comp">
                <div className="comp__head">
                  <h2>{c.name}</h2>
                  <span className="comp__score tnum">{score(c.score)}<small> / {c.max}</small></span>
                </div>
                <div className="mini-bar" style={{ height: 8 }}><i style={{ width: `${(c.score / c.max) * 100}%` }} /></div>
                <ul className="subs">
                  {c.subs.map((sub) => (
                    <li key={sub.name}>
                      <div className="subs__top"><b>{sub.name}</b><span className="mono small tnum">{score(sub.score)} / {sub.max}</span></div>
                      <p>{sub.reason}</p>
                      {sub.evidence.length > 0 && (
                        <div className="row-wrap" style={{ gap: 6 }}>
                          {sub.evidence.map((ev) => <button key={ev} className="chip chip--info evidence" onClick={() => jump(ev)}>{ev.replace(":", " ")}</button>)}
                        </div>
                      )}
                    </li>
                  ))}
                </ul>
              </section>
            ))}
          </div>
        )}

        <div className="grid-2" style={{ marginTop: "var(--s-5)" }}>
          <section className="card card-pad">
            <h2>Tokens per request</h2>
            <p className="small muted" style={{ margin: "4px 0 var(--s-4)" }}>Charged to the budget vs. what a send-everything client would have sent.</p>
            <div className="tok-chart">
              {d.prompts.map((p) => (
                <div key={p.seq} className="tok-row">
                  <span className="mono small">#{p.seq}</span>
                  <div className="tok-bars">
                    <i className="tok-base" style={{ width: `${(p.baseline_tokens / maxTok) * 100}%` }} />
                    <i className="tok-act" style={{ width: `${(p.total_tokens / maxTok) * 100}%` }} />
                  </div>
                  <span className="mono small tnum">{n(p.total_tokens)} / {n(p.baseline_tokens)}</span>
                </div>
              ))}
              {!d.prompts.length && <p className="muted small">No prompts.</p>}
            </div>
            <div className="row small muted" style={{ marginTop: 12 }}><span className="legend legend--act" /> charged <span className="legend legend--base" /> naive baseline</div>
          </section>
          <section className="card card-pad">
            <h2>Code</h2>
            <div className="seg" style={{ margin: "var(--s-3) 0" }}>
              <button aria-pressed={codeTab === "final"} onClick={() => setCodeTab("final")}>Final</button>
              <button aria-pressed={codeTab === "pre"} onClick={() => setCodeTab("pre")} disabled={!d.pre_bug_code}>Before the bug</button>
              <button aria-pressed={codeTab === "bug"} onClick={() => setCodeTab("bug")} disabled={!d.injected_bug}>With the bug</button>
            </div>
            {d.injected_bug && <p className="small" style={{ marginTop: 0 }}><span className="chip chip--bad">{d.injected_bug.id}</span> {d.injected_bug.description} <span className="muted">Broke: {d.injected_bug.broken_tests.join(", ")} ({d.injected_bug.method}).</span></p>}
            <div className="code-frame">
              <CodeEditor readOnly lang={s.lang} value={codeTab === "final" ? d.final_code : codeTab === "pre" ? d.pre_bug_code ?? "" : d.injected_bug?.mutated_code ?? ""} />
            </div>
          </section>
        </div>

        <section className="card card-pad" style={{ marginTop: "var(--s-5)" }}>
          <h2>Session replay</h2>
          <ol className="replay">
            {[...d.prompts.map((p) => ({ t: p.created_at, k: "p" as const, p })), ...d.runs.map((r) => ({ t: r.created_at, k: "r" as const, r }))]
              .sort((a, b) => a.t - b.t)
              .map((e) => e.k === "p" ? (
                <li key={`p${e.p.seq}`} id={`prompt-${e.p.seq}`} className="replay__item">
                  <div className="replay__meta"><span className="chip chip--info">prompt {e.p.seq}</span><span className="small muted">{timeOfDay(e.t)} · {e.p.phase}</span></div>
                  <div className="replay__body">
                    <p className="replay__prompt">{short(e.p.text, 420)}</p>
                    <div className="row-wrap small muted mono">
                      <span>charged {n(e.p.total_tokens)}</span><span>in {n(e.p.tokens_in)}</span><span>cached {n(e.p.tokens_cached)}</span><span>out {n(e.p.tokens_out)}</span>
                      <span style={{ color: "var(--ok)" }}>saved {n(e.p.saved_tokens)}</span><span>code: {e.p.context_parts.code_mode}</span>{e.p.applied ? <span>applied</span> : null}
                    </div>
                    {e.p.hints.length > 0 && <div className="row-wrap" style={{ gap: 6, marginTop: 6 }}>{e.p.hints.map((h) => <span key={h.code} className={`chip ${h.severity === "warn" ? "chip--warn" : h.severity === "block" ? "chip--bad" : ""}`}>{h.code.replace(/_/g, " ")}</span>)}</div>}
                    <details><summary className="small muted">Assistant reply</summary><pre className="replay__reply">{e.p.reply}</pre></details>
                  </div>
                </li>
              ) : (
                <li key={`r${e.r.id}`} id={`run-${e.r.id}`} className="replay__item">
                  <div className="replay__meta"><span className={`chip ${e.r.results.every((x) => x.passed) ? "chip--ok" : "chip--bad"}`}>{e.r.kind === "inject" ? "bug planted" : e.r.kind}</span><span className="small muted">{timeOfDay(e.t)} · {e.r.phase}</span></div>
                  <div className="replay__body row-wrap small">
                    {(["public", "hidden", "debug"] as const).map((k) => {
                      const rs = e.r.results.filter((x) => x.kind === k);
                      return rs.length ? <span key={k} className="mono">{k} {rs.filter((x) => x.passed).length}/{rs.length}</span> : null;
                    })}
                    {e.r.results.filter((x) => !x.passed).slice(0, 4).map((x) => <span key={x.name} className="chip chip--bad">{x.name}</span>)}
                  </div>
                </li>
              ))}
          </ol>
        </section>

        <div className="grid-2" style={{ marginTop: "var(--s-5)" }}>
          <section className="card card-pad">
            <h2>Integrity log</h2>
            {d.integrity.length === 0 ? <p className="muted small">No events recorded.</p> : (
              <ul className="integ">{d.integrity.map((e) => <li key={e.id}><span className={`chip ${e.type === "evaluator_override" ? "chip--info" : "chip--warn"}`}>{e.type.replace(/_/g, " ")}</span><span className="small">{e.detail}</span><span className="small muted">{timeOfDay(e.created_at)}</span></li>)}</ul>
            )}
          </section>
          <section className="card card-pad">
            <h2>Evaluator override</h2>
            <p className="small muted" style={{ marginTop: 4 }}>Replaces the total in the leaderboard and export. The computed score and your note stay on record.</p>
            {d.override && <div className="banner banner--warn small" style={{ marginBottom: 12 }}>Overridden to {score(d.override.total)}: {d.override.note}</div>}
            <form className="override" onSubmit={submitOverride}>
              <div className="field"><label htmlFor="ov-total">New total</label><input id="ov-total" className="input" inputMode="decimal" value={ovTotal} onChange={(e) => setOvTotal(e.target.value)} /></div>
              <div className="field" style={{ flex: 1 }}><label htmlFor="ov-note">Reason</label><input id="ov-note" className="input" value={ovNote} onChange={(e) => setOvNote(e.target.value)} /></div>
              <button className="btn" disabled={s.status !== "completed"}>Save override</button>
            </form>
          </section>
        </div>
      </main>
      {toast}
    </>
  );
}
