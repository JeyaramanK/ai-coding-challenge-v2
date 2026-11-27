import { useEffect, useState, type ReactNode } from "react";

export function Logo() {
  return (
    <a className="logo" href="/" aria-label="PromptForge home">
      <svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M2.5 21.5V12a9.5 9.5 0 0 1 19 0v9.5h-6V12a3.5 3.5 0 0 0-7 0v9.5z" /></svg>
      PromptForge
    </a>
  );
}

type Pref = "system" | "light" | "dark";

/** Three-state appearance control (System / Light / Dark), stored per device. */
export function ThemeToggle() {
  const [pref, setPref] = useState<Pref>(() => (localStorage.getItem("pf-theme") as Pref) || "system");
  useEffect(() => {
    const mq = matchMedia("(prefers-color-scheme: dark)");
    const apply = () => {
      const dark = pref === "dark" || (pref === "system" && mq.matches);
      document.documentElement.dataset.theme = dark ? "dark" : "light";
      window.dispatchEvent(new Event("pf-theme"));
    };
    apply();
    localStorage.setItem("pf-theme", pref);
    mq.addEventListener("change", apply);
    return () => mq.removeEventListener("change", apply);
  }, [pref]);
  return (
    <div className="seg" role="group" aria-label="Appearance">
      {(["system", "light", "dark"] as Pref[]).map((p) => (
        <button key={p} type="button" aria-pressed={pref === p} onClick={() => setPref(p)}>
          {p[0]!.toUpperCase() + p.slice(1)}
        </button>
      ))}
    </div>
  );
}

export function useTheme(): "dark" | "light" {
  const read = (): "dark" | "light" => (document.documentElement.dataset.theme === "light" ? "light" : "dark");
  const [t, setT] = useState(read);
  useEffect(() => {
    const on = () => setT(read());
    window.addEventListener("pf-theme", on);
    return () => window.removeEventListener("pf-theme", on);
  }, []);
  return t;
}

export function TopBar({ active, children }: { active?: "admin" | "evaluator" | "join"; children?: ReactNode }) {
  return (
    <header className="topbar">
      <Logo />
      <nav className="topnav" aria-label="App">
        <a href="#/admin" aria-current={active === "admin" ? "page" : undefined}>Admin</a>
        <a href="#/evaluator" aria-current={active === "evaluator" ? "page" : undefined}>Scorecards</a>
        <a href="#/join" aria-current={active === "join" ? "page" : undefined}>Candidate demo</a>
      </nav>
      <span className="spacer" />
      {children}
      <ThemeToggle />
    </header>
  );
}

export function useToast(): [ReactNode, (msg: string) => void] {
  const [msg, setMsg] = useState<string | null>(null);
  useEffect(() => {
    if (!msg) return;
    const t = setTimeout(() => setMsg(null), 4500);
    return () => clearTimeout(t);
  }, [msg]);
  return [msg ? <div className="toast" role="status">{msg}</div> : null, setMsg];
}
