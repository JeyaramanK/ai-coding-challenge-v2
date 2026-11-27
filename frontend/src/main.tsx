import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "./styles/app.css";
import "./styles/workspace.css";
import "./styles/pages.css";
import { Admin, ChallengeEditor } from "./pages/Admin";
import { Evaluator } from "./pages/Evaluator";
import { Join } from "./pages/Join";
import { SessionDetail } from "./pages/SessionDetail";
import { Workspace } from "./pages/Workspace";
import { auth } from "./lib/api";
import { useRoute } from "./lib/router";

function App() {
  const { parts, query } = useRoute();
  const [a, b, c] = parts;
  // One-time hand-off of a session token (e.g. reopening a session in a new tab); removed from the URL at once.
  const t = query.get("t");
  if (a === "session" && b && t) {
    auth.setSession(b, t);
    history.replaceState(null, "", `#/session/${b}`);
  }
  if (a === "session" && b) return <Workspace key={b} sessionId={b} />;
  if (a === "evaluator" && b === "session" && c) return <SessionDetail key={c} sessionId={c} />;
  if (a === "evaluator") return <Evaluator key={b ?? "default"} challengeId={b} />;
  if (a === "admin" && b === "new") return <ChallengeEditor />;
  if (a === "admin" && b === "edit" && c) return <ChallengeEditor key={c} id={c} />;
  if (a === "admin") return <Admin />;
  return <Join code={query.get("code") ?? ""} />;
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
