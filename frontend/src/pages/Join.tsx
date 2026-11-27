import { useEffect, useState } from "react";
import { TopBar } from "../components/Shell";
import { ApiError, auth, publicApi } from "../lib/api";
import { go } from "../lib/router";
import { n } from "../lib/format";

export function Join({ code: initial }: { code: string }) {
  const [code, setCode] = useState(initial || "MERGE-DEMO");
  const [name, setName] = useState("");
  const [lang, setLang] = useState("python");
  const [info, setInfo] = useState<Awaited<ReturnType<typeof publicApi.invite>> | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    setInfo(null);
    if (code.trim().length < 4) return;
    const t = setTimeout(() => publicApi.invite(code.trim()).then(setInfo).catch(() => setInfo(null)), 250);
    return () => clearTimeout(t);
  }, [code]);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) return setError("Write your name so the evaluator can find your scorecard.");
    setBusy(true);
    setError(null);
    try {
      const r = await publicApi.join(code.trim(), name.trim(), lang);
      auth.setSession(r.session_id, r.token);
      go(`/session/${r.session_id}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not start the session.");
      setBusy(false);
    }
  };

  return (
    <>
      <TopBar active="join" />
      <main className="page join">
        <div className="join__grid">
          <div>
            <p className="crumbs">Candidate</p>
            <h1 className="join__title">Start your assessment</h1>
            <p className="muted join__lead">
              You'll solve one coding task with a built-in AI assistant. After your first passing submission, a bug gets planted in
              your code for you to find and fix. Your score covers your prompts, your tests and your debugging, and it rewards using fewer tokens.
            </p>
            <ul className="join__rules">
              <li><b>Timer</b> starts when you press Start.</li>
              <li><b>Token budget</b> is shown live; the assistant locks when it runs out.</li>
              <li><b>Hidden tests</b> also score your solution. You only see their count.</li>
              <li><b>Integrity log</b> records leaving the tab and large pastes.</li>
            </ul>
          </div>
          <form className="card card-pad stack-4" onSubmit={submit} noValidate>
            <div className="field">
              <label htmlFor="j-code">Invite code</label>
              <input id="j-code" className="input mono" value={code} onChange={(e) => setCode(e.target.value)} autoComplete="off" />
            </div>
            {info ? (
              <div className="banner banner--info">
                <div>
                  <b>{info.title}</b>
                  <div className="small">{Math.round(info.time_limit_s / 60)} minutes · {n(info.token_budget)} tokens · {info.difficulty}</div>
                </div>
              </div>
            ) : code.trim().length >= 4 ? <p className="small muted">Looking up the invite code…</p> : null}
            <div className="field">
              <label htmlFor="j-name">Your name</label>
              <input id="j-name" className="input" value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" aria-invalid={!!error && !name.trim()} />
            </div>
            <div className="field">
              <label htmlFor="j-lang">Language</label>
              <select id="j-lang" className="select" value={lang} onChange={(e) => setLang(e.target.value)}>
                {(info?.languages ?? ["python", "javascript"]).map((l) => <option key={l} value={l}>{l === "python" ? "Python" : "JavaScript"}</option>)}
              </select>
            </div>
            {error && <p className="error-text" role="alert">{error}</p>}
            <button className="btn btn--primary btn--lg" disabled={busy || !info}>{busy ? <span className="spinner" /> : null}Start the assessment</button>
          </form>
        </div>
      </main>
    </>
  );
}
