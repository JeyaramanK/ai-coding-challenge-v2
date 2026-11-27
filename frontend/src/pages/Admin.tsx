import { useEffect, useState } from "react";
import { TopBar, useToast } from "../components/Shell";
import { adminApi, ApiError } from "../lib/api";
import { n } from "../lib/format";
import { go } from "../lib/router";
import type { ChallengeDef, ChallengeSummary, Lang, TestCaseDef } from "../lib/types";

export function Admin() {
  const [list, setList] = useState<ChallengeSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [toast, showToast] = useToast();
  useEffect(() => { adminApi.challenges().then(setList).catch((e) => setError(e instanceof ApiError ? e.message : String(e))); }, []);

  const copy = async (code: string) => {
    const link = `${location.origin}/app.html#/join?code=${encodeURIComponent(code)}`;
    try { await navigator.clipboard.writeText(link); showToast("Invite link copied."); } catch { showToast(link); }
  };

  return (
    <>
      <TopBar active="admin" />
      <main className="page">
        <div className="page-head">
          <div>
            <p className="crumbs">Admin</p>
            <h1>Challenges</h1>
            <p>Set the statement, languages, tests, planted bugs, time limit and token budget, then share the invite code.</p>
          </div>
          <span className="spacer" />
          <a className="btn btn--primary" href="#/admin/new">New challenge</a>
        </div>
        {error && <div className="banner banner--bad">{error}</div>}
        {!list ? <div className="skeleton" style={{ height: 180 }} /> : (
          <div className="grid-2">
            {list.map((c) => (
              <article key={c.id} className="card card-pad stack-4 ch-card">
                <div className="row">
                  <h2 style={{ fontSize: 24 }}>{c.title}</h2>
                  <span className="spacer" />
                  <span className="chip chip--ok"><span className="dot" />Live</span>
                </div>
                <p className="muted">{c.summary}</p>
                <dl className="facts">
                  <div><dt>Time limit</dt><dd>{Math.round(c.time_limit_s / 60)} min</dd></div>
                  <div><dt>Token budget</dt><dd>{n(c.token_budget)}</dd></div>
                  <div><dt>Tests</dt><dd>{c.tests.public} public · {c.tests.hidden} hidden · {c.tests.debug} debug</dd></div>
                  <div><dt>Languages</dt><dd>{c.languages.map((l) => (l === "python" ? "Python" : "JavaScript")).join(", ")}</dd></div>
                  <div><dt>Bugs to plant</dt><dd>{c.bugs}</dd></div>
                  <div><dt>Sessions</dt><dd>{c.completed} of {c.sessions} completed</dd></div>
                </dl>
                <div className="invite">
                  <span className="small muted">Invite code</span>
                  <code className="invite__code">{c.invite_code}</code>
                  <button className="btn btn--sm" onClick={() => copy(c.invite_code)}>Copy link</button>
                </div>
                <div className="row-wrap">
                  <a className="btn" href={`#/admin/edit/${c.id}`}>Edit</a>
                  <a className="btn" href={`#/evaluator/${c.id}`}>Open scorecards</a>
                  <a className="btn" href={`#/join?code=${encodeURIComponent(c.invite_code)}`}>Try as candidate</a>
                </div>
              </article>
            ))}
          </div>
        )}
        <section className="card card-pad rubric" style={{ marginTop: "var(--s-5)" }}>
          <h2>Scoring rubric</h2>
          <div className="grid-4" style={{ marginTop: "var(--s-4)" }}>
            {[["Prompt quality", 40, "Clarity, constraints and context use, token efficiency, prompts to a passing run."],
              ["Prompt improvement", 10, "Revisions that name the failing test, pass-rate gain, prompts staying lean."],
              ["Test cases", 30, "Public tests 10, hidden tests 20, on the first passing submission."],
              ["Debug test cases", 20, "Debug tests 12, regression suite 5, debug efficiency 3."]].map(([t, p, d]) => (
              <div key={String(t)} className="rubric__item"><div className="rubric__pts tnum">{p}</div><b>{t}</b><p className="small muted">{d}</p></div>
            ))}
          </div>
        </section>
      </main>
      {toast}
    </>
  );
}

const BLANK: ChallengeDef = {
  title: "", summary: "", statement_md: "## Title\n\nDescribe the task, the function signature and an example.\n", difficulty: "medium",
  languages: ["python"], entrypoint: { python: "solve" }, starter_code: { python: "def solve(x):\n    raise NotImplementedError\n" },
  time_limit_s: 1800, token_budget: 15000, per_request_cap: 3000, ref_solve_tokens: 2500, warn_levels: [0.7, 0.9],
  tests: [{ name: "example", kind: "public", args: [1], expected: 1, weight: 1, description: "" }], bugs: [],
};

type TestRow = { name: string; kind: TestCaseDef["kind"]; args: string; expected: string; weight: string };

export function ChallengeEditor({ id }: { id?: string }) {
  const [c, setC] = useState<ChallengeDef | null>(id ? null : BLANK);
  const [tests, setTests] = useState<TestRow[]>([]);
  const [bugs, setBugs] = useState("[]");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState(false);
  const [toast, showToast] = useToast();

  useEffect(() => {
    const init = (d: ChallengeDef) => {
      setC(d);
      setTests(d.tests.map((t) => ({ name: t.name, kind: t.kind, args: JSON.stringify(t.args), expected: JSON.stringify(t.expected), weight: String(t.weight) })));
      setBugs(JSON.stringify(d.bugs, null, 2));
    };
    if (id) adminApi.challenge(id).then(init).catch((e) => showToast(e instanceof ApiError ? e.message : String(e)));
    else init(BLANK);
  }, [id]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!c) return <><TopBar active="admin" /><main className="page"><div className="skeleton" style={{ height: 400 }} /></main></>;
  const set = <K extends keyof ChallengeDef>(k: K, v: ChallengeDef[K]) => setC({ ...c, [k]: v });
  const toggleLang = (l: Lang) => {
    const langs = c.languages.includes(l) ? c.languages.filter((x) => x !== l) : [...c.languages, l];
    setC({ ...c, languages: langs, entrypoint: { ...c.entrypoint, [l]: c.entrypoint[l] ?? (l === "python" ? "solve" : "solve") },
      starter_code: { ...c.starter_code, [l]: c.starter_code[l] ?? (l === "python" ? "def solve(x):\n    raise NotImplementedError\n" : "function solve(x) {\n  throw new Error(\"not implemented\");\n}\n") } });
  };

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    const errs: Record<string, string> = {};
    if (c.title.trim().length < 3) errs.title = "Write a title of at least 3 characters.";
    if (!c.languages.length) errs.languages = "Pick at least one language.";
    const parsed: TestCaseDef[] = [];
    tests.forEach((t, i) => {
      try {
        const args = JSON.parse(t.args);
        if (!Array.isArray(args)) throw new Error();
        parsed.push({ name: t.name.trim(), kind: t.kind, args, expected: JSON.parse(t.expected), weight: Number(t.weight) || 1 });
      } catch { errs[`test-${i}`] = "Arguments must be a JSON array and expected a JSON value."; }
    });
    let bugList: unknown[] = [];
    try { bugList = JSON.parse(bugs); if (!Array.isArray(bugList)) throw new Error(); } catch { errs.bugs = "The bug catalogue must be a JSON array."; }
    setErrors(errs);
    if (Object.keys(errs).length) return showToast(`${Object.keys(errs).length} field(s) need fixing.`);
    const payload: ChallengeDef = { ...c, tests: parsed, bugs: bugList };
    delete payload.id; delete payload.invite_code;
    delete (payload as { status?: string }).status;
    setSaving(true);
    try {
      const out = id ? await adminApi.update(id, payload) : await adminApi.create(payload);
      showToast(`Saved. Invite code: ${out.invite_code}`);
      setTimeout(() => go("/admin"), 900);
    } catch (err) { showToast(err instanceof ApiError ? err.message : "Save failed."); }
    finally { setSaving(false); }
  };

  return (
    <>
      <TopBar active="admin" />
      <main className="page">
        <p className="crumbs"><a href="#/admin">Challenges</a> / {id ? "Edit" : "New"}</p>
        <form onSubmit={save} className="editor" noValidate>
          <div className="page-head">
            <div><h1>{id ? c.title || "Edit challenge" : "New challenge"}</h1>{c.invite_code && <p>Invite code <code>{c.invite_code}</code></p>}</div>
            <span className="spacer" />
            <a className="btn" href="#/admin">Cancel</a>
            <button className="btn btn--primary" disabled={saving}>{saving ? <span className="spinner" /> : null}{id ? "Save changes" : "Create and launch"}</button>
          </div>
          <div className="editor__grid">
            <section className="card card-pad stack-4">
              <h2>Statement</h2>
              <div className="field"><label htmlFor="c-title">Title</label><input id="c-title" className="input" value={c.title} onChange={(e) => set("title", e.target.value)} aria-invalid={!!errors.title} />{errors.title && <span className="error-text">{errors.title}</span>}</div>
              <div className="field"><label htmlFor="c-sum">One-line summary</label><input id="c-sum" className="input" value={c.summary} onChange={(e) => set("summary", e.target.value)} /></div>
              <div className="field"><label htmlFor="c-md">Statement (markdown)</label><textarea id="c-md" className="textarea mono" style={{ minHeight: 220 }} value={c.statement_md} onChange={(e) => set("statement_md", e.target.value)} /></div>
              <div className="field">
                <span className="label">Languages</span>
                <div className="row">{(["python", "javascript"] as Lang[]).map((l) => (
                  <label key={l} className="check"><input type="checkbox" checked={c.languages.includes(l)} onChange={() => toggleLang(l)} />{l === "python" ? "Python" : "JavaScript"}</label>
                ))}</div>
                {errors.languages && <span className="error-text">{errors.languages}</span>}
              </div>
              {c.languages.map((l) => (
                <div key={l} className="grid-2" style={{ gridTemplateColumns: "1fr 2fr" }}>
                  <div className="field"><label htmlFor={`ep-${l}`}>{l === "python" ? "Python" : "JS"} function name</label><input id={`ep-${l}`} className="input mono" value={c.entrypoint[l] ?? ""} onChange={(e) => set("entrypoint", { ...c.entrypoint, [l]: e.target.value })} /></div>
                  <div className="field"><label htmlFor={`st-${l}`}>Starter code</label><textarea id={`st-${l}`} className="textarea mono" value={c.starter_code[l] ?? ""} onChange={(e) => set("starter_code", { ...c.starter_code, [l]: e.target.value })} /></div>
                </div>
              ))}
            </section>
            <section className="card card-pad stack-4">
              <h2>Limits and budget</h2>
              <div className="grid-2">
                <Num id="c-time" label="Time limit (minutes)" value={Math.round(c.time_limit_s / 60)} onChange={(v) => set("time_limit_s", v * 60)} />
                <Num id="c-budget" label="Token budget per candidate" value={c.token_budget} onChange={(v) => set("token_budget", v)} />
                <Num id="c-cap" label="Cap per request" value={c.per_request_cap} onChange={(v) => set("per_request_cap", v)} />
                <Num id="c-ref" label="Reference solve (tokens)" value={c.ref_solve_tokens} onChange={(v) => set("ref_solve_tokens", v)} help="Full token-efficiency marks at or under this." />
                <Num id="c-w1" label="First warning at (%)" value={Math.round(c.warn_levels[0] * 100)} onChange={(v) => set("warn_levels", [v / 100, c.warn_levels[1]])} />
                <Num id="c-w2" label="Second warning at (%)" value={Math.round(c.warn_levels[1] * 100)} onChange={(v) => set("warn_levels", [c.warn_levels[0], v / 100])} />
              </div>
              <div className="field"><label htmlFor="c-diff">Difficulty</label>
                <select id="c-diff" className="select" value={c.difficulty} onChange={(e) => set("difficulty", e.target.value as ChallengeDef["difficulty"])}><option value="easy">Easy</option><option value="medium">Medium</option><option value="hard">Hard</option></select>
              </div>
              <div className="banner banner--info small">Rubric: Prompt quality 40 · Prompt improvement 10 · Test cases 30 · Debug test cases 20.</div>
              <h2 style={{ marginTop: "var(--s-5)" }}>Bug catalogue</h2>
              <p className="small muted" style={{ margin: 0 }}>Each bug is a regex mutation applied once to the candidate's code after the first passing submission. It is kept only if it breaks a debug test. <code>fallback_code</code> is used when the pattern does not match.</p>
              <textarea className="textarea mono" style={{ minHeight: 200 }} value={bugs} onChange={(e) => setBugs(e.target.value)} aria-invalid={!!errors.bugs} aria-label="Bug catalogue JSON" />
              {errors.bugs && <span className="error-text">{errors.bugs}</span>}
            </section>
          </div>
          <section className="card card-pad" style={{ marginTop: "var(--s-5)" }}>
            <div className="row"><h2>Test cases</h2><span className="spacer" />
              <button type="button" className="btn btn--sm" onClick={() => setTests([...tests, { name: `test_${tests.length + 1}`, kind: "public", args: "[]", expected: "null", weight: "1" }])}>Add test</button>
            </div>
            <p className="small muted">Public tests are shown to candidates; hidden tests only as a count; debug tests appear after the bug is planted.</p>
            <table className="table tests-table">
              <thead><tr><th>Name</th><th>Kind</th><th>Arguments (JSON array)</th><th>Expected (JSON)</th><th>Weight</th><th /></tr></thead>
              <tbody>
                {tests.map((t, i) => (
                  <tr key={i} style={{ cursor: "default" }}>
                    <td><input className="input mono" aria-label="Test name" value={t.name} onChange={(e) => setTests(tests.map((x, j) => j === i ? { ...x, name: e.target.value } : x))} /></td>
                    <td><select className="select" aria-label="Kind" value={t.kind} onChange={(e) => setTests(tests.map((x, j) => j === i ? { ...x, kind: e.target.value as TestRow["kind"] } : x))}><option value="public">public</option><option value="hidden">hidden</option><option value="debug">debug</option></select></td>
                    <td><input className="input mono" aria-label="Arguments" aria-invalid={!!errors[`test-${i}`]} value={t.args} onChange={(e) => setTests(tests.map((x, j) => j === i ? { ...x, args: e.target.value } : x))} />{errors[`test-${i}`] && <span className="error-text">{errors[`test-${i}`]}</span>}</td>
                    <td><input className="input mono" aria-label="Expected" value={t.expected} onChange={(e) => setTests(tests.map((x, j) => j === i ? { ...x, expected: e.target.value } : x))} /></td>
                    <td style={{ width: 80 }}><input className="input mono" aria-label="Weight" value={t.weight} onChange={(e) => setTests(tests.map((x, j) => j === i ? { ...x, weight: e.target.value } : x))} /></td>
                    <td><button type="button" className="btn btn--sm btn--danger" onClick={() => setTests(tests.filter((_, j) => j !== i))}>Remove</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        </form>
      </main>
      {toast}
    </>
  );
}

function Num({ id, label, value, onChange, help }: { id: string; label: string; value: number; onChange: (v: number) => void; help?: string }) {
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <input id={id} className="input mono" inputMode="numeric" value={value} onChange={(e) => onChange(Number(e.target.value.replace(/[^\d.]/g, "")) || 0)} />
      {help && <span className="help">{help}</span>}
    </div>
  );
}
