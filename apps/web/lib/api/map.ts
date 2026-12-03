import type { CallState } from "@heckle/ui";
import type { Schemas } from "./client";

const CALL: Record<Schemas["CallStatus"], CallState> = {
  queued: "queued",
  dialing: "dialing",
  in_call: "in-call",
  judging: "judging",
  done: "done",
  no_answer: "no-answer",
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
