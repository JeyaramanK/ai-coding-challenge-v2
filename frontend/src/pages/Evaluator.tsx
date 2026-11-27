import { useEffect, useState } from "react";
import { TopBar, useToast } from "../components/Shell";
import { adminApi, ApiError } from "../lib/api";
import { n, pct, score } from "../lib/format";
import { go } from "../lib/router";
import type { ChallengeSummary, SessionRow } from "../lib/types";

type Data = Awaited<ReturnType<typeof adminApi.sessions>>;

export function Evaluator({ challengeId }: { challengeId?: string }) {
  const [list, setList] = useState<ChallengeSummary[] | null>(null);
  const [data, setData] = useState<Data | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<null | "export" | "synthetic">(null);
  const [toast, showToast] = useToast();
  const cid = challengeId ?? list?.[0]?.id;

  useEffect(() => { adminApi.challenges().then(setList).catch((e) => setError(e instanceof ApiError ? e.message : String(e))); }, []);
  useEffect(() => {
    if (!cid) return;
    setData(null);
    adminApi.sessions(cid).then(setData).catch((e) => setError(e instanceof ApiError ? e.message : String(e)));
  }, [cid]);

  const rows = data?.sessions ?? [];
  const scored = rows.filter((r) => r.total !== null);
  const avg = scored.length ? scored.reduce((a, r) => a + (r.total ?? 0), 0) / scored.length : null;
  const tokens = rows.reduce((a, r) => a + r.tokens_used, 0);
  const baseline = rows.reduce((a, r) => a + r.baseline_tokens, 0);
  const saved = rows.reduce((a, r) => a + r.saved_tokens, 0);

  const doExport = async () => {
    if (!cid) return;
    setBusy("export");
    try { await adminApi.exportXlsx(cid); showToast("Excel file downloaded: Summary, Scorecards, Token Analytics and Integrity Log."); }
    catch (e) { showToast(e instanceof ApiError ? e.message : "Export failed."); }
    finally { setBusy(null); }
  };
  const regenerate = async () => {
    if (!cid) return;
    setBusy("synthetic");
    try { await adminApi.synthetic(cid); setData(await adminApi.sessions(cid)); showToast("Five synthetic candidates replayed through the real pipeline."); }
    catch (e) { showToast(e instanceof ApiError ? e.message : "Could not regenerate."); }
    finally { setBusy(null); }
  };

  return (
    <>
      <TopBar active="evaluator" />
      <main className="page">
        <div className="page-head">
          <div>
            <p className="crumbs">Evaluator</p>
            <h1>Scorecards</h1>
            <p>Every score is out of 100 and explains itself. Click a candidate to see the reasons and the evidence.</p>
          </div>
          <span className="spacer" />
          {list && list.length > 1 && (
            <select className="select" style={{ width: 260 }} value={cid} onChange={(e) => go(`/evaluator/${e.target.value}`)} aria-label="Challenge">
              {list.map((c) => <option key={c.id} value={c.id}>{c.title}</option>)}
            </select>
          )}
          <button className="btn" onClick={regenerate} disabled={!cid || !!busy}>{busy === "synthetic" ? <span className="spinner" /> : null}Replay synthetic candidates</button>
          <button className="btn btn--primary" onClick={doExport} disabled={!cid || !rows.length || !!busy}>{busy === "export" ? <span className="spinner" /> : <DownloadIcon />}Export to Excel</button>
        </div>
        {error && <div className="banner banner--bad">{error}</div>}

        <div className="grid-4" style={{ marginBottom: "var(--s-5)" }}>
          <div className="card kpi"><div className="label">Candidates</div><div className="value tnum">{rows.length}</div><div className="sub">{scored.length} scored</div></div>
          <div className="card kpi"><div className="label">Average score</div><div className="value tnum">{avg === null ? "–" : avg.toFixed(1)}</div><div className="sub">out of 100</div></div>
          <div className="card kpi"><div className="label">Tokens used</div><div className="value tnum">{n(tokens)}</div><div className="sub">{rows.length ? `${n(tokens / rows.length)} per candidate` : "–"}</div></div>
          <div className="card kpi"><div className="label">Saved by context engine</div><div className="value tnum" style={{ color: "var(--ok)" }}>{pct(baseline ? saved / baseline : 0)}</div><div className="sub">{n(saved)} of {n(baseline)} naive tokens</div></div>
        </div>

        <div className="stack-4">
          <section className="card">
            <div className="card-pad" style={{ paddingBottom: 0 }}><h2>Leaderboard</h2></div>
            {!data ? <div className="card-pad"><div className="skeleton" style={{ height: 200 }} /></div> : rows.length === 0 ? (
              <div className="empty">No sessions yet. Share the invite code <code>{data.challenge.invite_code}</code>.</div>
            ) : (
              <div style={{ overflowX: "auto" }}>
                <table className="table">
                  <thead><tr>
                    <th>#</th><th>Candidate</th><th className="num">Total</th><th>Prompt quality /40</th><th>Improvement /10</th><th>Tests /30</th><th>Debug /20</th>
                    <th className="num">Tokens</th><th className="num">Budget</th><th className="num">Prompts</th><th>Flags</th>
                  </tr></thead>
                  <tbody>
                    {rows.map((r, i) => (
                      <tr key={r.id} onClick={() => go(`/evaluator/session/${r.id}`)} tabIndex={0} onKeyDown={(e) => e.key === "Enter" && go(`/evaluator/session/${r.id}`)}>
                        <td className="muted tnum">{i + 1}</td>
                        <td>
                          <div style={{ fontWeight: 500 }}>{r.candidate_name}</div>
                          <div className="row" style={{ gap: 6, marginTop: 2 }}>
                            {r.persona && <span className="chip">{r.persona}</span>}
                            {r.status !== "completed" && <span className="chip chip--info">{r.phase === "debug" ? "debugging" : "live"}</span>}
                            {r.overridden && <span className="chip chip--warn">overridden</span>}
                          </div>
                        </td>
                        <td className="num" style={{ fontSize: 18, fontFamily: "var(--font-display)" }}>{score(r.total)}</td>
                        <Bar v={r.prompt_quality} max={40} /><Bar v={r.prompt_improvement} max={10} /><Bar v={r.test_cases} max={30} /><Bar v={r.debug} max={20} />
                        <td className="num">{n(r.tokens_used)}</td>
                        <td className="num">{data ? pct(r.tokens_used / data.challenge.token_budget) : "–"}</td>
                        <td className="num">{r.prompts}</td>
                        <td>{r.integrity_events ? <span className="chip chip--warn">{r.integrity_events}</span> : <span className="muted small">none</span>}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
          <div className="grid-2">
            <section className="card card-pad">
              <h2>Correctness vs AI usage</h2>
              <p className="small muted" style={{ margin: "4px 0 var(--s-4)" }}>Top-left is best: a high score on few tokens.</p>
              {data && <Scatter rows={scored} budget={data.challenge.token_budget} />}
            </section>
            <section className="card card-pad">
              <h2>Token cost per candidate</h2>
              <p className="small muted" style={{ margin: "4px 0 var(--s-4)" }}>Charged to the budget vs. what resending everything would have cost.</p>
              <CostChart rows={rows} />
            </section>
          </div>
        </div>
      </main>
      {toast}
    </>
  );
}

function Bar({ v, max }: { v: number | null; max: number }) {
  return (
    <td>
      <div className="row" style={{ gap: 8 }}>
        <div className="mini-bar" style={{ flex: 1 }}><i style={{ width: `${((v ?? 0) / max) * 100}%` }} /></div>
        <span className="mono small tnum" style={{ width: 34, textAlign: "right" }}>{score(v)}</span>
      </div>
    </td>
  );
}

function Scatter({ rows, budget }: { rows: SessionRow[]; budget: number }) {
  const W = 420, H = 320, P = { l: 40, r: 16, t: 12, b: 36 };
  const maxX = Math.max(budget, ...rows.map((r) => r.tokens_used));
  const x = (v: number) => P.l + (v / maxX) * (W - P.l - P.r);
  const y = (v: number) => P.t + (1 - v / 100) * (H - P.t - P.b);
  // Nudge labels apart when two points sit close together.
  const placed: { x: number; y: number }[] = [];
  const labelY = new Map<string, number>();
  [...rows].sort((a, b) => (b.total ?? 0) - (a.total ?? 0)).forEach((r) => {
    const px = x(r.tokens_used);
    let ly = y(r.total ?? 0) + 4;
    while (placed.some((q) => Math.abs(q.x - px) < 90 && Math.abs(q.y - ly) < 14)) ly += 14;
    placed.push({ x: px, y: ly });
    labelY.set(r.id, ly);
  });
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="scatter" role="img" aria-label="Scatter plot of total score against tokens used">
      {[0, 25, 50, 75, 100].map((t) => (
        <g key={t}><line x1={P.l} x2={W - P.r} y1={y(t)} y2={y(t)} className="grid-line" /><text x={P.l - 8} y={y(t) + 4} textAnchor="end" className="axis">{t}</text></g>
      ))}
      {[0, 0.5, 1].map((f) => (
        <text key={f} x={x(f * maxX)} y={H - 12} textAnchor="middle" className="axis">{n(f * maxX)}</text>
      ))}
      <line x1={x(budget)} x2={x(budget)} y1={P.t} y2={H - P.b} className="budget-line" />
      <text x={x(budget) - 4} y={P.t + 10} textAnchor="end" className="axis">budget</text>
      {rows.map((r) => (
        <g key={r.id} className="pt" onClick={() => go(`/evaluator/session/${r.id}`)}>
          <circle cx={x(r.tokens_used)} cy={y(r.total ?? 0)} r={7} />
          <text x={x(r.tokens_used) + (x(r.tokens_used) > W - 120 ? -11 : 11)} y={labelY.get(r.id) ?? y(r.total ?? 0) + 4} textAnchor={x(r.tokens_used) > W - 120 ? "end" : "start"} className="pt-label">
            {r.candidate_name.split(" ")[0]} {score(r.total)}
          </text>
        </g>
      ))}
      <text x={W / 2} y={H} textAnchor="middle" className="axis">tokens used</text>
    </svg>
  );
}

function CostChart({ rows }: { rows: SessionRow[] }) {
  if (!rows.length) return <p className="muted small">No sessions yet.</p>;
  const max = Math.max(1, ...rows.map((r) => Math.max(r.baseline_tokens, r.tokens_used)));
  return (
    <div className="cost">
      {rows.map((r) => (
        <div key={r.id} className="cost__row">
          <span className="cost__name">{r.candidate_name}</span>
          <div className="tok-bars"><i className="tok-base" style={{ width: `${(r.baseline_tokens / max) * 100}%` }} /><i className="tok-act" style={{ width: `${(r.tokens_used / max) * 100}%` }} /></div>
          <span className="mono small tnum muted">{n(r.tokens_used)} / {n(r.baseline_tokens)}</span>
        </div>
      ))}
      <div className="row small muted" style={{ marginTop: 8 }}><span className="legend legend--act" /> charged <span className="legend legend--base" /> naive baseline</div>
    </div>
  );
}

function DownloadIcon() {
  return <svg viewBox="0 0 16 16" aria-hidden="true"><path d="M8 2v8m0 0L4.5 6.5M8 10l3.5-3.5M3 13h10" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" /></svg>;
}

