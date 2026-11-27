export const n = (v: number | null | undefined, digits = 0): string =>
  v === null || v === undefined ? "–" : v.toLocaleString("en-US", { maximumFractionDigits: digits, minimumFractionDigits: digits });

export const pct = (v: number | null | undefined, digits = 0): string =>
  v === null || v === undefined ? "–" : `${(v * 100).toFixed(digits)}%`;

export const score = (v: number | null | undefined): string =>
  v === null || v === undefined ? "–" : Number.isInteger(v) ? String(v) : v.toFixed(1);

export const clock = (seconds: number): string => {
  const s = Math.max(0, Math.floor(seconds));
  const m = Math.floor(s / 60);
  return `${String(m).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
};

export const duration = (seconds: number): string => {
  const m = Math.round(seconds / 60);
  return m < 1 ? `${Math.round(seconds)} s` : `${m} min`;
};

export const timeOfDay = (epoch: number): string =>
  new Date(epoch * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });

export const short = (value: unknown, max = 80): string => {
  const s = typeof value === "string" ? value : JSON.stringify(value);
  return s.length > max ? `${s.slice(0, max - 1)}…` : s;
};
