import type { HintPreview, Meter } from "../lib/types";
import { n, pct } from "../lib/format";

const LEVEL_COLOR: Record<Meter["level"], string> = { ok: "var(--ok)", warn: "var(--warn)", critical: "var(--bad)", exhausted: "var(--bad)" };
const LEVEL_LABEL: Record<Meter["level"], string> = { ok: "On track", warn: "Watch usage", critical: "Nearly out", exhausted: "Exhausted" };

export function Sparkline({ values, height = 40 }: { values: number[]; height?: number }) {
  if (!values.length) return <div className="spark-empty small muted">No requests yet</div>;
  const max = Math.max(...values, 1);
  const avg = values.reduce((a, b) => a + b, 0) / values.length;
  return (
    <div className="spark" style={{ height }} role="img" aria-label={`Tokens per request, last ${values.length}: ${values.join(", ")}`}>
      {values.map((v, i) => (
        <i key={i} style={{ height: `${Math.max(6, (v / max) * 100)}%` }} className={v > 2 * avg && values.length >= 3 ? "is-hi" : ""} title={`${n(v)} tokens`} />
      ))}
    </div>
  );
}

/** The candidate-facing live token meter: budget, trend, warnings, savings and the pending prompt's estimate. */
export function TokenMeter({ meter, preview }: { meter: Meter; preview: HintPreview | null }) {
  const pending = preview?.est_context_tokens ?? 0;
  const usedPct = Math.min(1, meter.pct);
  const pendPct = Math.min(1 - usedPct, pending / meter.budget);
  const savedPct = meter.baseline_total ? meter.saved_total / meter.baseline_total : 0;
  return (
    <section className="meter card" aria-label="Token budget">
      <div className="meter__head">
        <span className="label">Token budget</span>
        <span className="chip" style={{ color: LEVEL_COLOR[meter.level], background: "transparent", padding: 0 }}>
          <span className="dot" /> {LEVEL_LABEL[meter.level]}
        </span>
      </div>
      <div className="meter__nums">
        <span className="meter__big tnum">{n(meter.remaining)}</span>
        <span className="muted small">left of {n(meter.budget)}</span>
      </div>
      <div className="meter__bar" role="meter" aria-valuemin={0} aria-valuemax={meter.budget} aria-valuenow={meter.used} aria-label="Tokens used">
        <i style={{ width: pct(usedPct, 2), background: LEVEL_COLOR[meter.level] }} />
        {pending > 0 && <i className="meter__pending" style={{ width: pct(pendPct, 2) }} />}
        <span className="meter__tick" style={{ left: "70%" }} />
        <span className="meter__tick" style={{ left: "90%" }} />
      </div>
      <div className="meter__row small">
        <span className="muted">{pct(meter.pct)} used · {meter.requests} {meter.requests === 1 ? "request" : "requests"}</span>
        <span className="muted">{meter.avg_per_request ? `≈ ${meter.est_prompts_left} prompts left` : ""}</span>
      </div>
      {pending > 0 && (
        <div className="meter__row small">
          <span>Next request ≈ <b className="tnum">{n(pending)}</b> tokens</span>
          {preview?.baseline_tokens ? <span className="muted">naive: {n(preview.baseline_tokens)}</span> : null}
        </div>
      )}
      <div className="meter__trend">
        <span className="label">Per request</span>
        <Sparkline values={meter.trend} />
      </div>
      <div className="meter__saved small">
        <span>Saved by context engine</span>
        <b className="tnum">{n(meter.saved_total)} <span className="muted">({pct(savedPct)})</span></b>
      </div>
      {meter.warning && <div className={`banner ${meter.level === "ok" ? "banner--info" : meter.level === "warn" ? "banner--warn" : "banner--bad"}`} role="alert">{meter.warning}</div>}
    </section>
  );
}
