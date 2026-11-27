// Shapes returned by the PromptForge API (backend/app/types.py and services/sessions.py).

export type Lang = "python" | "javascript";
export type Phase = "solve" | "debug" | "done";

export interface Hint {
  code: string;
  severity: "info" | "warn" | "block";
  message: string;
  est_saving: number;
}

export interface Meter {
  budget: number;
  used: number;
  remaining: number;
  pct: number;
  level: "ok" | "warn" | "critical" | "exhausted";
  requests: number;
  avg_per_request: number;
  est_prompts_left: number;
  trend: number[];
  saved_total: number;
  baseline_total: number;
  locked: boolean;
  warning: string | null;
}

export interface ContextParts {
  system: number;
  brief: number;
  summary: number;
  recent_turns: number;
  code: number;
  code_mode: "full" | "diff" | "none";
  test_feedback: number;
  prompt: number;
}

export interface PromptView {
  seq: number;
  phase: Phase;
  text: string;
  reply: string;
  code: string | null;
  applied: number;
  tokens_in: number;
  tokens_cached: number;
  tokens_out: number;
  total_tokens: number;
  baseline_tokens: number;
  saved_tokens: number;
  provider: string;
  model: string;
  latency_ms: number;
  hints: Hint[];
  context_parts: ContextParts;
  created_at: number;
  features?: Record<string, unknown>;
}

export interface TestResult {
  name: string;
  kind: "public" | "hidden" | "debug";
  passed: boolean;
  weight: number;
  args: unknown[];
  expected: unknown;
  got: string | null;
  error: string | null;
}

export interface RunView {
  id: number;
  phase: Phase;
  kind: "run" | "submit" | "inject" | "final";
  created_at: number;
  error: string | null;
  results: TestResult[];
  hidden_summary: { passed: number; total: number } | null;
  public_rate: number | null;
  debug_rate: number | null;
  hidden_rate?: number | null;
  regression_rate?: number | null;
}

export interface PublicTest {
  name: string;
  args: unknown[];
  expected: unknown;
  description: string;
}

export interface CandidateState {
  session: {
    id: string;
    candidate_name: string;
    lang: Lang;
    status: "active" | "completed";
    phase: Phase;
    started_at: number;
    ends_at: number;
    server_now: number;
    code: string;
  };
  challenge: {
    id: string;
    title: string;
    statement_md: string;
    difficulty: string;
    entrypoint: string;
    time_limit_s: number;
    per_request_cap: number;
    public_tests: PublicTest[];
    hidden_count: number;
  };
  debug: { message: string; failing_tests: PublicTest[] } | null;
  meter: Meter;
  prompts: PromptView[];
  runs: RunView[];
  snapshots: { id: number; source: string; created_at: number; size: number }[];
  provider: string;
}

export interface HintPreview {
  est_tokens: number;
  est_context_tokens: number;
  baseline_tokens?: number;
  parts?: ContextParts;
  hints: Hint[];
  blocked: boolean;
}

export interface SubScore {
  name: string;
  score: number;
  max: number;
  reason: string;
  evidence: string[];
}

export interface Component {
  key: string;
  name: string;
  score: number;
  max: number;
  subs: SubScore[];
}

export interface ScoreCard {
  total: number;
  components: Component[];
  integrity_flags: string[];
  token_summary: Record<string, number>;
  computed_at: number;
}

export interface SessionRow {
  id: string;
  candidate_name: string;
  persona: string | null;
  synthetic: boolean;
  lang: Lang;
  status: string;
  phase: Phase;
  total: number | null;
  computed_total: number | null;
  overridden: boolean;
  prompt_quality: number | null;
  prompt_improvement: number | null;
  test_cases: number | null;
  debug: number | null;
  tokens_used: number;
  prompts: number;
  saved_tokens: number;
  baseline_tokens: number;
  duration_s: number;
  integrity_events: number;
  bug_injected: boolean;
}

export interface ChallengeSummary {
  id: string;
  title: string;
  summary: string;
  difficulty: string;
  languages: Lang[];
  time_limit_s: number;
  token_budget: number;
  invite_code: string;
  tests: { public: number; hidden: number; debug: number };
  bugs: number;
  sessions: number;
  completed: number;
  created_at: number;
}

export interface TestCaseDef {
  name: string;
  kind: "public" | "hidden" | "debug";
  args: unknown[];
  expected: unknown;
  weight: number;
  description?: string;
}

export interface ChallengeDef {
  id?: string;
  invite_code?: string;
  title: string;
  summary: string;
  statement_md: string;
  difficulty: "easy" | "medium" | "hard";
  languages: Lang[];
  entrypoint: Partial<Record<Lang, string>>;
  starter_code: Partial<Record<Lang, string>>;
  time_limit_s: number;
  token_budget: number;
  per_request_cap: number;
  ref_solve_tokens: number;
  warn_levels: [number, number];
  tests: TestCaseDef[];
  bugs: unknown[];
  mock?: unknown;
}

export interface SessionDetail {
  summary: SessionRow;
  challenge: { id: string; title: string; token_budget: number; ref_solve_tokens: number };
  score: ScoreCard | null;
  override: { total: number; note: string; at: number; previous: number | null } | null;
  injected_bug: { id: string; description: string; method: string; broken_tests: string[]; mutated_code: string } | null;
  pre_bug_code: string | null;
  final_code: string;
  prompts: PromptView[];
  runs: (RunView & { results: TestResult[] })[];
  integrity: { id: number; type: string; detail: string; created_at: number }[];
  snapshots: { id: number; source: string; code: string; created_at: number }[];
  meter: Meter;
}
