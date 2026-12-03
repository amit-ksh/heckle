import { http, HttpResponse, delay } from "msw";
import type { Schemas } from "@/lib/api/client";
import { API_URL } from "@/lib/api/client";
import * as fx from "./fixtures";

/** Handlers only match the API origin, so Next.js' own /runs, /agents... requests are never intercepted. */
const B = API_URL;

type S = Schemas;

const page = <T>(items: T[]) => ({ items, next_cursor: null });
const notFound = (what: string) => HttpResponse.json(fx.errorBody("not_found", `${what} not found`), { status: 404 });
const json = <T>(body: T, status = 200) => HttpResponse.json(body as never, { status });

/** SSE body that replays the fixture run sequence, one event every `gapMs`. */
export function sseStream(events: { type: string }[], gapMs = 50, onComplete?: () => void): Response {
  const enc = new TextEncoder();
  let i = 0;
  const stream = new ReadableStream<Uint8Array>({
    async pull(controller) {
      if (i >= events.length) {
        onComplete?.();
        controller.close();
        return;
      }
      if (i > 0 && gapMs > 0) await new Promise((r) => setTimeout(r, gapMs));
      const ev = events[i++];
      controller.enqueue(enc.encode(`id: ${i}\nevent: ${ev.type}\ndata: ${JSON.stringify(ev)}\n\n`));
    },
  });
  return new Response(stream, { headers: { "Content-Type": "text/event-stream", "Cache-Control": "no-cache" } });
}

/**
 * Mock state: once the run stream has been replayed, the run reads back as finished, like the real
 * backend would. Without this a refetch after `run.done` would revert the run to "judging".
 */
let runFinished = false;
const currentRun = (): S["Run"] => (runFinished ? fx.RUN_DONE : fx.RUN);
const currentSummary = (): S["RunSummary"] => (runFinished ? { ...fx.RUN_SUMMARY, status: "done" } : fx.RUN_SUMMARY);
/** Test helper: back to the initial "judging" state. */
export const resetMockState = () => {
  runFinished = false;
};

/** One handler per operationId in contracts/openapi.json. */
export const handlers = [
  // health
  http.get(`${B}/health`, () => json({ status: "ok" })),
  http.get(`${B}/health/ready`, () => json({ status: "ok" })),

  // agents
  http.get(`${B}/agents`, () => json(page([fx.AGENT]))),
  http.post(`${B}/agents`, async ({ request }) => {
    const body = (await request.json()) as S["AgentCreate"];
    return json({ ...fx.AGENT, ...body, id: fx.fixtureId("agt", 2), latest_version: null, authorisation: null } as S["Agent"], 201);
  }),
  http.get(`${B}/agents/:id`, ({ params }) => (params.id === fx.AGENT_ID ? json(fx.AGENT) : notFound("Agent"))),
  http.patch(`${B}/agents/:id`, async ({ params, request }) => {
    if (params.id !== fx.AGENT_ID) return notFound("Agent");
    return json({ ...fx.AGENT, ...((await request.json()) as object) } as S["Agent"]);
  }),
  http.post(`${B}/agents/:id/authorise`, async ({ params, request }) => {
    if (params.id !== fx.AGENT_ID) return notFound("Agent");
    const body = (await request.json()) as S["AuthorisationRequest"];
    return json({ ...fx.AGENT, authorisation: { kind: body.kind, evidence: body.evidence ?? null, attested_at: fx.STAMP } } as unknown as S["Agent"]);
  }),
  http.post(`${B}/agents/:id/versions`, async ({ params, request }) => {
    if (params.id !== fx.AGENT_ID) return notFound("Agent");
    const body = (await request.json()) as Partial<S["AgentVersion"]>;
    return json({ ...fx.VERSION, ...body, id: fx.fixtureId("av", 4), label: "v4" } as S["AgentVersion"], 201);
  }),
  http.post(`${B}/agents/:id/test-call`, ({ params }) =>
    params.id === fx.AGENT_ID ? json({ id: fx.fixtureId("call", 901), agent_id: fx.AGENT_ID, status: "queued" } as S["TestCall"], 202) : notFound("Agent"),
  ),
  // The path contains a literal colon ("gauntlets:generate"); escape it so MSW doesn't read a param.
  http.post(`${B}/agents/:id/gauntlets\\:generate`, ({ params }) => (params.id === fx.AGENT_ID ? json(fx.GAUNTLET, 201) : notFound("Agent"))),

  // gauntlets + scenarios
  http.get(`${B}/gauntlets/:id`, ({ params }) => (params.id === fx.GAUNTLET_ID ? json(fx.GAUNTLET) : notFound("Gauntlet"))),
  http.patch(`${B}/gauntlets/:id`, async ({ params, request }) => {
    if (params.id !== fx.GAUNTLET_ID) return notFound("Gauntlet");
    return json({ ...fx.GAUNTLET, ...((await request.json()) as object) } as S["Gauntlet"]);
  }),
  http.post(`${B}/gauntlets/:id/scenarios`, async ({ params, request }) => {
    if (params.id !== fx.GAUNTLET_ID) return notFound("Gauntlet");
    const body = (await request.json()) as Partial<S["Scenario"]>;
    return json({ ...fx.SCENARIOS[0], ...body, id: fx.fixtureId("scn", 11), gauntlet_id: fx.GAUNTLET_ID } as S["Scenario"], 201);
  }),
  http.patch(`${B}/scenarios/:id`, async ({ params, request }) => {
    const scenario = fx.SCENARIOS.find((s) => s.id === params.id);
    if (!scenario) return notFound("Scenario");
    const patch = Object.fromEntries(Object.entries((await request.json()) as object).filter(([, v]) => v !== null));
    return json({ ...scenario, ...patch } as S["Scenario"]);
  }),
  http.delete(`${B}/scenarios/:id`, ({ params }) =>
    fx.SCENARIOS.some((s) => s.id === params.id) ? new HttpResponse(null, { status: 204 }) : notFound("Scenario"),
  ),

  // hecklers
  http.get(`${B}/hecklers`, () => json(page(fx.HECKLERS))),
  http.post(`${B}/hecklers`, async ({ request }) => {
    const body = (await request.json()) as S["HecklerCreate"];
    return json({ ...body, id: fx.fixtureId("hkl", 8), is_library: false, created_at: fx.STAMP } as S["Heckler"], 201);
  }),

  // runs
  http.get(`${B}/runs`, () => json(page([currentSummary()]))),
  http.post(`${B}/runs`, async ({ request }) => {
    const body = (await request.json()) as S["RunCreate"];
    if (!body.confirm) {
      return json({
        kind: "estimate",
        call_count: fx.RUN.calls.length,
        estimated_duration_ms: 600_000,
        estimated_cost_cents: fx.RUN.estimated_cost_cents,
        budget_cents: body.budget_cents,
      });
    }
    return json({ ...fx.RUN, status: "queued" } as S["Run"]);
  }),
  http.get(`${B}/runs/:id`, ({ params }) => (params.id === fx.RUN_ID ? json(currentRun()) : notFound("Run"))),
  http.post(`${B}/runs/:id/cancel`, ({ params }) => (params.id === fx.RUN_ID ? json({ ...fx.RUN, status: "cancelled" } as S["Run"]) : notFound("Run"))),
  http.get(`${B}/runs/:id/events`, async ({ params }) => {
    if (params.id !== fx.RUN_ID) return notFound("Run");
    await delay(20);
    return sseStream(fx.runEventSequence(), 50, () => {
      runFinished = true;
    });
  }),
  http.post(`${B}/runs/:id/report-card`, async ({ params, request }) => {
    if (params.id !== fx.RUN_ID) return notFound("Run");
    const body = (await request.json().catch(() => ({}))) as { visibility?: "private" | "public" };
    const visibility = body.visibility ?? "private";
    return json({
      ...fx.REPORT,
      visibility,
      share_token: visibility === "public" ? fx.SHARE_TOKEN : null,
      share_url: visibility === "public" ? `/r/${fx.SHARE_TOKEN}` : null,
    } as S["ReportCard"]);
  }),

  // calls
  http.get(`${B}/calls/:id`, ({ params }) => {
    const call = fx.CALLS[String(params.id)];
    return call ? json(call) : notFound("Call");
  }),

  // findings + locked tests
  http.get(`${B}/findings`, () => json(page([fx.FINDING]))),
  http.patch(`${B}/findings/:id`, async ({ params, request }) => {
    if (params.id !== fx.FINDING_ID) return notFound("Finding");
    const body = (await request.json()) as S["FindingUpdate"];
    return json({ ...fx.FINDING, status: body.status, resolution_reason: body.reason ?? null } as S["Finding"]);
  }),
  http.post(`${B}/findings/:id/lock`, ({ params }) => (params.id === fx.FINDING_ID ? json(fx.LOCKED_TEST, 201) : notFound("Finding"))),
  http.post(`${B}/locked-tests/:id/verify`, ({ params }) => (params.id === fx.LOCK_ID ? json(fx.VERIFICATION, 202) : notFound("Locked test"))),
  http.get(`${B}/verifications/:id`, ({ params }) => (params.id === fx.VERIFY_ID ? json(fx.VERIFICATION) : notFound("Verification"))),

  // public
  http.post(`${B}/public/heckle-me`, () => json(fx.PUBLIC_HECKLE, 202)),
  http.get(`${B}/r/:token`, ({ params }) => (params.token === fx.SHARE_TOKEN ? json(fx.REPORT) : notFound("Report card"))),

  // webhooks (called by Twilio, never by the app; mocked for completeness)
  http.post(`${B}/twilio/status`, () => json({ accepted: true })),
  http.post(`${B}/twilio/recording`, () => json({ accepted: true })),
];
