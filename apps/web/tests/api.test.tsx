import { readFileSync } from "node:fs";
import path from "node:path";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import openapiTS, { astToString } from "openapi-typescript";
import { describe, expect, it } from "vitest";
import { prepareSpec } from "../scripts/prepare-spec.mjs";
import { API_URL, ApiError, normaliseError, setTokenGetter } from "@/lib/api/client";
import { SseParser, applyRunEvent, backoffDelay, useRunEvents } from "@/lib/api/events";
import * as hooks from "@/lib/api/hooks";
import { qk } from "@/lib/api/hooks";
import { callState, claimsLabel, formatDuration } from "@/lib/api/map";
import { handlers } from "@/lib/mocks/handlers";
import * as fx from "@/lib/mocks/fixtures";
import { server } from "@/lib/mocks/server";

const CONTRACT = path.resolve(__dirname, "../../../contracts/openapi.json");
const contract = JSON.parse(readFileSync(CONTRACT, "utf8")) as {
  paths: Record<string, Record<string, { operationId?: string } | undefined>>;
};
const METHODS = ["get", "post", "put", "patch", "delete"];
const operations = Object.entries(contract.paths).flatMap(([p, item]) =>
  METHODS.filter((m) => item[m]).map((m) => ({ method: m, path: p, id: item[m]!.operationId! })),
);

function wrapper() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const Wrap = ({ children }: { children: React.ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  return { client, Wrap };
}

describe("contract coverage", () => {
  it("has an MSW handler for every HTTP operation in contracts/openapi.json", () => {
    const registered = new Set(
      handlers.map((h) => {
        const info = h.info as { method: string; path: string };
        // A backslash-escaped colon is literal ("gauntlets\:generate"); other colons are params.
        const p = String(info.path)
          .replace(API_URL, "")
          .replace(/\\:/g, "@@")
          .replace(/:(\w+)/g, "{$1}")
          .replace(/@@/g, ":");
        return `${info.method.toLowerCase()} ${p}`;
      }),
    );
    const missing = operations.filter((o) => !registered.has(`${o.method} ${o.path}`)).map((o) => `${o.id} (${o.method} ${o.path})`);
    expect(missing).toEqual([]);
  });

  it("has a query or mutation hook for every app-facing operation", () => {
    const skipped = new Set(["streamRunEvents", "receiveTwilioRecording", "receiveTwilioStatus", "relayConversation", "receiveClerkWebhook", "createCiCheck", "getCiCheck", "receiveTwilioAnswer"]);
    const exported = new Set(Object.keys(hooks));
    const missing = operations.filter((o) => !skipped.has(o.id)).filter((o) => !exported.has(`use${o.id[0].toUpperCase()}${o.id.slice(1)}`));
    expect(missing.map((o) => o.id)).toEqual([]);
  });

  it("keeps schema.d.ts in sync with contracts/openapi.json (run `pnpm gen:api`)", async () => {
    const ast = await openapiTS(prepareSpec(CONTRACT) as never);
    const gen = astToString(ast);
    const generated = gen.slice(gen.indexOf("export interface paths")).trim();
    // The CLI prepends a "do not edit" banner; compare everything from the first export.
    const raw = readFileSync(path.resolve(__dirname, "../lib/api/schema.d.ts"), "utf8");
    const onDisk = raw.slice(raw.indexOf("export interface paths")).trim();
    expect(onDisk.replace(/\r\n/g, "\n")).toBe(generated.replace(/\r\n/g, "\n"));
  });
});

describe("client", () => {
  it("normalises the contract error envelope", () => {
    const e = normaliseError(409, { error: { code: "conflict", message: "Already locked", details: { id: "x" } } });
    expect(e).toBeInstanceOf(ApiError);
    expect(e).toMatchObject({ status: 409, code: "conflict", message: "Already locked", details: { id: "x" } });
  });

  it("falls back to a generic error for non-contract bodies", () => {
    expect(normaliseError(502, "<html>").code).toBe("internal_error");
    expect(normaliseError(400, null).code).toBe("request_failed");
  });

  it("attaches the session token as a bearer header", async () => {
    let auth: string | null = null;
    server.use(
      http.get(`${API_URL}/agents`, ({ request }) => {
        auth = request.headers.get("authorization");
        return HttpResponse.json({ items: [], next_cursor: null });
      }),
    );
    setTokenGetter(async () => "tok_123");
    const { Wrap } = wrapper();
    const { result } = renderHook(() => hooks.useListAgents(), { wrapper: Wrap });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(auth).toBe("Bearer tok_123");
    setTokenGetter(async () => null);
  });
});

describe("query hooks", () => {
  it("lists runs from the fixture", async () => {
    const { Wrap } = wrapper();
    const { result } = renderHook(() => hooks.useListRuns(), { wrapper: Wrap });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(result.current.data?.items[0]).toMatchObject({ id: fx.RUN_ID, number: 128, agent_name: "Clinic booking line" });
  });

  it("gets a call with its transcript and claims", async () => {
    const { Wrap } = wrapper();
    const { result } = renderHook(() => hooks.useGetCall(fx.CALL_SUMMARIES[0].id), { wrapper: Wrap });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(result.current.data?.claims.map((c) => c.outcome)).toEqual(["contradicted", "unverified", "consistent", "contradicted"]);
    expect(result.current.data?.turns).toHaveLength(6);
  });

  it("surfaces 404s as ApiError with the contract code", async () => {
    const { Wrap } = wrapper();
    const { result } = renderHook(() => hooks.useGetAgent(fx.fixtureId("agt", 99)), { wrapper: Wrap });
    await waitFor(() => expect(result.current.isError).toBe(true));
    expect(result.current.error).toBeInstanceOf(ApiError);
    expect((result.current.error as ApiError).code).toBe("not_found");
  });

  it("does not fetch while the id is undefined", () => {
    const { Wrap } = wrapper();
    const { result } = renderHook(() => hooks.useGetRun(undefined), { wrapper: Wrap });
    expect(result.current.fetchStatus).toBe("idle");
  });
});

describe("mutation hooks", () => {
  it("lockFinding returns the locked test and invalidates findings + locked tests", async () => {
    const { client, Wrap } = wrapper();
    client.setQueryData(qk.findings, { stale: true });
    client.setQueryData(qk.lockedTests, { stale: true });
    const { result } = renderHook(() => hooks.useLockFinding(), { wrapper: Wrap });
    let locked: Awaited<ReturnType<typeof result.current.mutateAsync>> | undefined;
    await act(async () => {
      locked = await result.current.mutateAsync(fx.FINDING_ID);
    });
    expect(locked).toMatchObject({ id: fx.LOCK_ID, number: 14 });
    expect(client.getQueryState(qk.findings)?.isInvalidated).toBe(true);
    expect(client.getQueryState(qk.lockedTests)?.isInvalidated).toBe(true);
  });

  it("createRun without confirm returns an estimate, with confirm a run", async () => {
    const { Wrap } = wrapper();
    const { result } = renderHook(() => hooks.useCreateRun(), { wrapper: Wrap });
    const base = { agent_version_id: fx.VERSION_ID, budget_cents: 500, gauntlet_id: fx.GAUNTLET_ID, max_call_duration_ms: 240_000, confirm: false };
    let estimate: Awaited<ReturnType<typeof result.current.mutateAsync>> | undefined;
    await act(async () => {
      estimate = await result.current.mutateAsync(base);
    });
    expect(estimate?.kind).toBe("estimate");
    let run: typeof estimate;
    await act(async () => {
      run = await result.current.mutateAsync({ ...base, confirm: true });
    });
    expect(run?.kind).toBe("run");
  });

  it("deleteScenario resolves on 204", async () => {
    const { Wrap } = wrapper();
    const { result } = renderHook(() => hooks.useDeleteScenario(), { wrapper: Wrap });
    await act(async () => {
      await result.current.mutateAsync(fx.SCENARIOS[0].id);
    });
    expect(result.current.isSuccess).toBe(true);
  });
});

describe("run events", () => {
  it("parses SSE messages split across chunks", () => {
    const p = new SseParser();
    expect(p.push('id: 1\nevent: call.status\ndata: {"a":')).toEqual([]);
    expect(p.push('1}\n\n: keepalive\n\nid: 2\ndata: x\n\n')).toEqual([
      { id: "1", event: "call.status", data: '{"a":1}' },
      { id: "2", event: undefined, data: "x" },
    ]);
  });

  it("backs off exponentially up to a cap", () => {
    expect([0, 1, 2, 3, 10].map(backoffDelay)).toEqual([500, 1000, 2000, 4000, 10_000]);
  });

  it("applies events to the cached run", () => {
    const { client } = wrapper();
    client.setQueryData(qk.run(fx.RUN_ID), fx.RUN);
    const call = fx.CALL_SUMMARIES[3];
    applyRunEvent(client, fx.RUN_ID, { type: "call.status", call_id: call.id, status: "done" });
    applyRunEvent(client, fx.RUN_ID, { type: "call.verdict", call_id: call.id, verdict: "inconclusive", claim_counts: { consistent: 0, contradicted: 0, unverified: 0 } });
    applyRunEvent(client, fx.RUN_ID, { type: "run.done", run_id: fx.RUN_ID, status: "done" });
    const run = client.getQueryData<typeof fx.RUN>(qk.run(fx.RUN_ID))!;
    expect(run.status).toBe("done");
    expect(run.calls[3]).toMatchObject({ status: "done", verdict: "inconclusive" });
  });

  it("streams the mocked sequence into the cache and closes on run.done", async () => {
    const { client, Wrap } = wrapper();
    client.setQueryData(qk.run(fx.RUN_ID), fx.RUN);
    const { result } = renderHook(() => useRunEvents(fx.RUN_ID), { wrapper: Wrap });
    await waitFor(() => expect(result.current.state).toBe("closed"), { timeout: 5000 });
    expect(result.current.lastEvent).toMatchObject({ type: "run.done", status: "done" });
    expect(result.current.progress).toEqual({ completed: 5, total: 5 });
    expect(client.getQueryData<typeof fx.RUN>(qk.run(fx.RUN_ID))?.status).toBe("done");
  });

  it("reconnects with Last-Event-ID after the stream drops", async () => {
    const seen: (string | null)[] = [];
    server.use(
      http.get(`${API_URL}/runs/:id/events`, ({ request }) => {
        seen.push(request.headers.get("last-event-id"));
        const enc = new TextEncoder();
        const first = seen.length === 1;
        const body = first
          ? `id: 1\nevent: run.progress\ndata: ${JSON.stringify({ type: "run.progress", run_id: fx.RUN_ID, completed_calls: 1, total_calls: 5 })}\n\n`
          : `id: 2\nevent: run.done\ndata: ${JSON.stringify({ type: "run.done", run_id: fx.RUN_ID, status: "done" })}\n\n`;
        return new HttpResponse(enc.encode(body), { headers: { "Content-Type": "text/event-stream" } });
      }),
    );
    const { Wrap } = wrapper();
    const { result } = renderHook(() => useRunEvents(fx.RUN_ID), { wrapper: Wrap });
    await waitFor(() => expect(result.current.state).toBe("closed"), { timeout: 5000 });
    expect(seen).toEqual([null, "1"]);
  });
});

describe("mapping", () => {
  it("maps API statuses to design-system states", () => {
    expect(callState("in_call")).toBe("in-call");
    expect(callState("no_answer")).toBe("no-answer");
    // Infrastructure interruptions are connection failures, never agent failures.
    expect(callState("interrupted_by_infra")).toBe("couldnt-connect");
  });
  it("formats durations and claim counts", () => {
    expect(formatDuration(194_000)).toBe("03:14");
    expect(formatDuration(null)).toBeUndefined();
    expect(claimsLabel({ consistent: 1, contradicted: 1, unverified: 1 })).toBe("1 / 3");
    expect(claimsLabel({ consistent: 0, contradicted: 0, unverified: 0 })).toBeUndefined();
  });
});
