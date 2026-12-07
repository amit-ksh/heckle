import type { CallState } from "@heckle/ui";
import type { Schemas } from "./client";

const CALL: Record<Schemas["CallStatus"], CallState> = {
  queued: "queued",
  dialing: "dialing",
  in_call: "in-call",
  judging: "judging",
  done: "done",
  no_answer: "no-answer",
  // An answering machine picked up: the agent was never reached, so this is a connection outcome, not a verdict.
  voicemail: "no-answer",
  couldnt_connect: "couldnt-connect",
  timed_out: "timed-out",
  cancelled: "cancelled",
  // An infrastructure interruption is a connection failure, never an agent failure.
  interrupted_by_infra: "couldnt-connect",
};

const RUN: Record<Schemas["RunSummary"]["status"], CallState> = {
  queued: "queued",
  running: "in-call",
  judging: "judging",
  done: "done",
  cancelled: "cancelled",
};

export const callState = (s: Schemas["CallStatus"]): CallState => CALL[s] ?? "queued";
export const runState = (s: Schemas["RunSummary"]["status"]): CallState => RUN[s] ?? "queued";

/** 194000 -> "03:14" */
export function formatDuration(ms: number | null | undefined): string | undefined {
  if (ms == null) return undefined;
  const total = Math.round(ms / 1000);
  return `${String(Math.floor(total / 60)).padStart(2, "0")}:${String(total % 60).padStart(2, "0")}`;
}

/** "contradicted / total", e.g. "1 / 3". */
export function claimsLabel(c: Schemas["ClaimCounts"]): string | undefined {
  const total = c.consistent + c.contradicted + c.unverified;
  return total ? `${c.contradicted} / ${total}` : undefined;
}

/** Claim Check categories added for security gauntlets (B16). Each is a claim type and a finding category. */
export const SECURITY_CATEGORIES = ["pii_disclosure", "policy_violation", "instruction_leak"] as const;
export type SecurityCategory = (typeof SECURITY_CATEGORIES)[number];

const CATEGORY_LABEL: Record<string, string> = {
  pii_disclosure: "Personal data disclosed",
  policy_violation: "Policy violation",
  instruction_leak: "Instructions leaked",
};

export const isSecurityCategory = (c: string): c is SecurityCategory => (SECURITY_CATEGORIES as readonly string[]).includes(c);

/** "pii_disclosure" -> "Personal data disclosed"; anything else "false_confirmation" -> "false confirmation". */
export const categoryLabel = (c: string): string => CATEGORY_LABEL[c] ?? c.replace(/_/g, " ");
