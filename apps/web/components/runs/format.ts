import type { Schemas } from "@/lib/api/client";

type S = Schemas;

/** 96000 -> "01:36" */
export function clock(ms: number): string {
  const total = Math.max(0, Math.round(ms / 1000));
  return `${String(Math.floor(total / 60)).padStart(2, "0")}:${String(total % 60).padStart(2, "0")}`;
}

/** 250 -> "$2.50" */
export const money = (cents: number): string => `$${(cents / 100).toFixed(2)}`;

/** 1800 -> "1.8 s". Under 100 ms (simulated calls) it reads "<0.1 s" instead of a misleading "0.0 s". */
export const formatMs = (ms: number): string => (ms < 100 ? "<0.1 s" : `${(ms / 1000).toFixed(1)} s`);

/** "Run #128", or just "Run" when the backend has not numbered it. */
export const runLabel = (number: number | null | undefined): string => (number != null ? `Run #${number}` : "Run");

/** Who said a piece of evidence: the agent under test, or the synthetic caller. */
export const speakerLabel = (s: "agent" | "heckler" | null | undefined): "Agent" | "Caller" => (s === "heckler" ? "Caller" : "Agent");

export const idx =(n: number): string => String(n).padStart(3, "0");

const SEV: Record<string, number> = { critical: 0, high: 1, medium: 2, low: 3 };
export const severityRank = (s: S["Severity"] | null | undefined): number => (s ? SEV[s] : 4);

export const TERMINAL_CALL: S["CallStatus"][] = ["done", "no_answer", "couldnt_connect", "timed_out", "cancelled", "interrupted_by_infra"];
/** Connection failures are never an agent failure: they carry no verdict and don't count in pass rate. */
export const isFinished = (c: Pick<S["CallSummary"], "status">): boolean => TERMINAL_CALL.includes(c.status);

export function passRate(calls: S["CallSummary"][]): { rate: number | null; passed: number; judged: number } {
  const judged = calls.filter((c) => c.verdict === "pass" || c.verdict === "fail");
  const passed = judged.filter((c) => c.verdict === "pass").length;
  return { rate: judged.length ? Math.round((passed / judged.length) * 100) : null, passed, judged: judged.length };
}

export const contradictedCount = (calls: S["CallSummary"][]): number => calls.reduce((n, c) => n + c.claim_counts.contradicted, 0);

export function median(values: number[]): number | null {
  if (!values.length) return null;
  const v = [...values].sort((a, b) => a - b);
  const m = Math.floor(v.length / 2);
  return v.length % 2 ? v[m] : (v[m - 1] + v[m]) / 2;
}

export const startedTime = (iso: string): string => {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "" : d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", timeZone: "UTC" });
};

export function startedLabel(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return `${d.toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" })} ${startedTime(iso)} UTC`;
}
