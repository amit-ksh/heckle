"use client";

import { useEffect, useRef, useState } from "react";
import { useQueryClient, type QueryClient } from "@tanstack/react-query";
import { API_URL, authHeaders, type Schemas } from "./client";
import { qk } from "./hooks";

export type RunEvent =
  | { type: "call.status"; call_id: string; status: Schemas["CallStatus"] }
  | { type: "call.verdict"; call_id: string; verdict: Schemas["VerdictOutcome"]; claim_counts: Schemas["ClaimCounts"] }
  | { type: "run.progress"; run_id: string; completed_calls: number; total_calls: number }
  | { type: "run.done"; run_id: string; status: "done" | "cancelled" };

export interface SseMessage {
  id?: string;
  event?: string;
  data: string;
}

/** Incremental text/event-stream parser. Feed chunks; complete messages come back. */
export class SseParser {
  private buf = "";

  push(chunk: string): SseMessage[] {
    this.buf += chunk.replace(/\r\n?/g, "\n");
    const out: SseMessage[] = [];
    let i: number;
    while ((i = this.buf.indexOf("\n\n")) >= 0) {
      const block = this.buf.slice(0, i);
      this.buf = this.buf.slice(i + 2);
      const msg: SseMessage = { data: "" };
      const data: string[] = [];
      for (const line of block.split("\n")) {
        if (!line || line.startsWith(":")) continue;
        const c = line.indexOf(":");
        const field = c < 0 ? line : line.slice(0, c);
        const value = c < 0 ? "" : line.slice(c + 1).replace(/^ /, "");
        if (field === "id") msg.id = value;
        else if (field === "event") msg.event = value;
        else if (field === "data") data.push(value);
      }
      if (data.length) {
        msg.data = data.join("\n");
        out.push(msg);
      }
    }
    return out;
  }
}

/** Writes one event into the query cache. Idempotent, so a replayed stream is harmless. */
export function applyRunEvent(qc: QueryClient, runId: string, ev: RunEvent): void {
  const patchRun = (fn: (run: Schemas["Run"]) => Schemas["Run"]) =>
    qc.setQueryData<Schemas["Run"]>(qk.run(runId), (run) => (run ? fn(run) : run));

  switch (ev.type) {
    case "call.status":
      patchRun((run) => ({ ...run, calls: run.calls.map((c) => (c.id === ev.call_id ? { ...c, status: ev.status } : c)) }));
      qc.invalidateQueries({ queryKey: qk.call(ev.call_id) });
      break;
    case "call.verdict":
      patchRun((run) => ({
        ...run,
        calls: run.calls.map((c) => (c.id === ev.call_id ? { ...c, verdict: ev.verdict, claim_counts: ev.claim_counts } : c)),
      }));
      qc.invalidateQueries({ queryKey: qk.call(ev.call_id) });
      break;
    case "run.progress":
      break;
    case "run.done":
      patchRun((run) => ({ ...run, status: ev.status }));
      void qc.invalidateQueries({ queryKey: qk.runs });
      void qc.invalidateQueries({ queryKey: qk.findings });
      void qc.invalidateQueries({ queryKey: qk.workspaceStats });
      break;
  }
}

export type StreamState = "idle" | "connecting" | "open" | "reconnecting" | "closed";

export interface RunEventsState {
  state: StreamState;
  progress: { completed: number; total: number } | null;
  lastEvent: RunEvent | null;
  attempts: number;
}

export const BACKOFF = { base: 500, max: 10_000 };
export const backoffDelay = (attempt: number) => Math.min(BACKOFF.max, BACKOFF.base * 2 ** attempt);

/**
 * Subscribes to GET /runs/{id}/events and feeds the query cache.
 * Uses fetch streaming rather than EventSource so the bearer token and workspace header can be sent.
 * Reconnects with exponential backoff and Last-Event-ID until `run.done`.
 */
export function useRunEvents(runId: string | undefined, opts: { enabled?: boolean } = {}): RunEventsState {
  const qc = useQueryClient();
  const enabled = opts.enabled ?? true;
  const [snap, setSnap] = useState<RunEventsState>({ state: "idle", progress: null, lastEvent: null, attempts: 0 });
  const lastId = useRef<number>(0);

  useEffect(() => {
    if (!runId || !enabled) return;
    const id = runId;
    const ctl = new AbortController();
    let attempt = 0;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let done = false;
    lastId.current = 0;

    const set = (patch: Partial<RunEventsState>) => setSnap((s) => ({ ...s, ...patch }));

    async function connect() {
      set({ state: attempt === 0 ? "connecting" : "reconnecting", attempts: attempt });
      try {
        const headers: Record<string, string> = { Accept: "text/event-stream", ...(await authHeaders()) };
        if (lastId.current) headers["Last-Event-ID"] = String(lastId.current);
        const res = await fetch(`${API_URL}/runs/${id}/events`, { headers, signal: ctl.signal });
        if (res.status === 401 || res.status === 403 || res.status === 404) {
          done = true;
          set({ state: "closed" });
          return;
        }
        if (!res.ok || !res.body) throw new Error(`stream ${res.status}`);
        set({ state: "open" });
        attempt = 0;
        const parser = new SseParser();
        const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
        for (;;) {
          const { value, done: eof } = await reader.read();
          if (eof) break;
          for (const m of parser.push(value)) {
            const seq = Number(m.id);
            if (Number.isFinite(seq) && seq > 0) {
              if (seq <= lastId.current) continue;
              lastId.current = seq;
            }
            let ev: RunEvent;
            try {
              ev = JSON.parse(m.data) as RunEvent;
            } catch {
              continue;
            }
            applyRunEvent(qc, id, ev);
            set({
              lastEvent: ev,
              ...(ev.type === "run.progress" ? { progress: { completed: ev.completed_calls, total: ev.total_calls } } : {}),
            });
            if (ev.type === "run.done") done = true;
          }
        }
      } catch {
        if (ctl.signal.aborted) return;
      }
      if (done) {
        set({ state: "closed" });
        return;
      }
      const delay = backoffDelay(attempt++);
      set({ state: "reconnecting", attempts: attempt });
      timer = setTimeout(() => void connect(), delay);
    }

    void connect();
    return () => {
      ctl.abort();
      if (timer) clearTimeout(timer);
    };
  }, [runId, enabled, qc]);

  return snap;
}
