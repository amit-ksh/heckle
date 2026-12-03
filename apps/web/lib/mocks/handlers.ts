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

/** Agents created through the app, and the live gauntlet scenarios (edits round-trip in mock mode). */
let createdAgents: S["Agent"][] = [];
let gauntletName: string = fx.GAUNTLET.name;
let scenarioState: S["Scenario"][] = [...fx.GAUNTLET.scenarios];
let newScenarioCount = 0;
let mainAgent: S["Agent"] = fx.AGENT;
const allAgents = (): S["Agent"][] => [mainAgent, ...createdAgents];
const findAgent = (id: unknown) => allAgents().find((a) => a.id === id);
const saveAgent = (agent: S["Agent"]) => {
  if (agent.id === fx.AGENT_ID) mainAgent = agent;
  else createdAgents = createdAgents.map((a) => (a.id === agent.id ? agent : a));
  return agent;
};
const currentGauntlet = (): S["Gauntlet"] => ({ ...fx.GAUNTLET, name: gauntletName, scenarios: scenarioState });
/** Emergency, premium-rate and short-code numbers, as the backend blocks them. */
const isBlockedNumber = (n: string) => /^\+(1911|1900|449|911|112|999)/.test(n.replace(/\s/g, ""));
const BLOCKED = fx.errorBody("blocked_number", "Emergency numbers, premium-rate numbers and short codes are blocked");

/** Verifications started through the app: the first poll is still queued, the next one has the result. */
const verifications = new Map<string, { versionId: string; polls: number }>();

function versionLabel(id: string): string {
  if (id === fx.VERSION_ID) return "v3";
  if (id === fx.PREV_VERSION_ID) return "v2";
  return allAgents().find((a) => a.latest_version?.id === id)?.latest_version?.label ?? "v?";
}

/**
 * v3 fixes the bug, v2 still has it, anything else (a version made in the app) never connects:
 * the mock agent doesn't pick up, which must not read as a failure.
 */
function verificationFor(id: string, advance: boolean): S["Verification"] | undefined {
  const st = verifications.get(id);
  if (!st) return undefined;
  if (advance) st.polls += 1;
  const label = versionLabel(st.versionId);
  const base = { id, locked_test_id: fx.LOCK_ID, before: fx.VERIFICATION.before, created_at: fx.STAMP };
  if (st.polls < 2) return { ...base, after: null, outcome: null, like_for_like: null };
  const side = (receipt: S["Receipt"] | null, call_id: string): S["VerificationSide"] => ({
    call_id,
    run_id: fx.RUN_ID,
    run_number: 128,
    agent_version_label: label,
    receipt,
  });
  if (st.versionId === fx.VERSION_ID) return { ...base, after: fx.VERIFICATION.after, outcome: "fix_verified", like_for_like: true };
  if (st.versionId === fx.PREV_VERSION_ID) return { ...base, after: side(fx.RECEIPTS[0], fx.fixtureId("call", 130)), outcome: "still_failing", like_for_like: true };
  return { ...base, after: side(null, fx.FLAKY_CALL_ID), outcome: null, like_for_like: null };
}

/** Test helper: back to the initial state. */
export const resetMockState = () => {
  verifications.clear();
  mainAgent = fx.AGENT;
  runFinished = false;
  createdAgents = [];
  gauntletName = fx.GAUNTLET.name;
  scenarioState = [...fx.GAUNTLET.scenarios];
  newScenarioCount = 0;
};

/** One handler per operationId in contracts/openapi.json. */
export const handlers = [
  // health
  http.get(`${B}/health`, () => json({ status: "ok" })),
  http.get(`${B}/health/ready`, () => json({ status: "ok" })),

  // agents
  http.get(`${B}/agents`, () => json(page(allAgents()))),
  http.post(`${B}/agents`, async ({ request }) => {
    const body = (await request.json()) as S["AgentCreate"];
    if (isBlockedNumber(body.phone_number)) return json(BLOCKED, 422);
    const agent = {
      ...fx.AGENT,
      ...body,
      id: fx.fixtureId("agt", 2 + createdAgents.length),
      latest_version: fx.VERSION,
      authorisation: null,
    } as S["Agent"];
    createdAgents = [...createdAgents, agent];
    return json(agent, 201);
  }),
  http.get(`${B}/agents/:id`, ({ params }) => {
    const a = findAgent(params.id);
    return a ? json(a) : notFound("Agent");
  }),
  http.patch(`${B}/agents/:id`, async ({ params, request }) => {
    const a = findAgent(params.id);
    if (!a) return notFound("Agent");
    const patch = (await request.json()) as Partial<S["Agent"]>;
    if (patch.phone_number && isBlockedNumber(patch.phone_number)) return json(BLOCKED, 422);
    return json(saveAgent({ ...a, ...patch } as S["Agent"]));
  }),
  http.post(`${B}/agents/:id/authorise`, async ({ params, request }) => {
    const a = findAgent(params.id);
    if (!a) return notFound("Agent");
    const body = (await request.json()) as S["AuthorisationRequest"];
    const authorisation = { kind: body.kind, evidence: body.evidence ?? null, attested_by: "usr_mock", verified_at: null };
    return json(saveAgent({ ...a, authorisation } as S["Agent"]));
  }),
  http.post(`${B}/agents/:id/versions`, async ({ params, request }) => {
    const a = findAgent(params.id);
    if (!a) return notFound("Agent");
    const body = (await request.json()) as Partial<S["AgentVersion"]>;
    const next = Number(/\d+/.exec(a.latest_version?.label ?? "v0")?.[0] ?? 0) + 1;
    const version = {
      ...fx.VERSION,
      ...body,
      agent_id: a.id,
      id: fx.fixtureId("av", 10 + next),
      label: body.label || `v${next}`,
      created_at: new Date().toISOString(),
    } as S["AgentVersion"];
    saveAgent({ ...a, latest_version: version });
    return json(version, 201);
  }),
  http.post(`${B}/agents/:id/test-call`, ({ params }) => {
    const a = findAgent(params.id);
    if (!a) return notFound("Agent");
    if (!a.authorisation) return json(fx.errorBody("not_authorised_number", "Confirm you may test this number first"), 403);
    return json({ id: fx.fixtureId("call", 901), agent_id: a.id, status: "queued" } as S["TestCall"], 202);
  }),
  http.get(`${B}/agents/:id/test-call/:call_id`, ({ params }) => {
    const a = findAgent(params.id);
    if (!a) return notFound("Agent");
    return json({ id: String(params.call_id), agent_id: a.id, status: "done", answered: true } as S["TestCall"]);
  }),
  // The path contains a literal colon ("gauntlets:generate"); escape it so MSW doesn't read a param.
  http.post(`${B}/agents/:id/gauntlets\\:generate`, ({ params }) => {
    const a = findAgent(params.id);
    return a ? json({ ...currentGauntlet(), agent_id: a.id }, 201) : notFound("Agent");
  }),

  // gauntlets + scenarios
  http.get(`${B}/gauntlets/:id`, ({ params }) => (params.id === fx.GAUNTLET_ID ? json(currentGauntlet()) : notFound("Gauntlet"))),
  http.patch(`${B}/gauntlets/:id`, async ({ params, request }) => {
    if (params.id !== fx.GAUNTLET_ID) return notFound("Gauntlet");
    gauntletName = ((await request.json()) as { name: string }).name;
    return json(currentGauntlet());
  }),
  http.post(`${B}/gauntlets/:id/scenarios`, async ({ params, request }) => {
    if (params.id !== fx.GAUNTLET_ID) return notFound("Gauntlet");
    const body = (await request.json()) as Partial<S["Scenario"]>;
    const scenario = { ...fx.SCENARIOS[0], ...body, id: fx.fixtureId("scn", 11 + newScenarioCount++), gauntlet_id: fx.GAUNTLET_ID } as S["Scenario"];
    scenarioState = [...scenarioState, scenario];
    return json(scenario, 201);
  }),
  http.patch(`${B}/scenarios/:id`, async ({ params, request }) => {
    const scenario = scenarioState.find((s) => s.id === params.id);
    if (!scenario) return notFound("Scenario");
    const patch = Object.fromEntries(Object.entries((await request.json()) as object).filter(([, v]) => v !== null));
    const next = { ...scenario, ...patch } as S["Scenario"];
    scenarioState = scenarioState.map((s) => (s.id === next.id ? next : s));
    return json(next);
  }),
  http.delete(`${B}/scenarios/:id`, ({ params }) => {
    if (!scenarioState.some((s) => s.id === params.id)) return notFound("Scenario");
    scenarioState = scenarioState.filter((s) => s.id !== params.id);
    return new HttpResponse(null, { status: 204 });
  }),

  // hecklers
  http.get(`${B}/hecklers`, () => json(page(fx.HECKLERS))),
  http.post(`${B}/hecklers`, async ({ request }) => {
    const body = (await request.json()) as S["HecklerCreate"];
    return json({ ...body, id: fx.fixtureId("hkl", 8), is_library: false, created_at: fx.STAMP } as S["Heckler"], 201);
  }),

  // runs
  http.get(`${B}/runs`, () => json(page([currentSummary(), fx.RUN_PREV_SUMMARY]))),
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
  http.get(`${B}/runs/:id`, ({ params }) => {
    if (params.id === fx.RUN_PREV_ID) return json(fx.RUN_PREV);
    return params.id === fx.RUN_ID ? json(currentRun()) : notFound("Run");
  }),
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
    if (params.id === fx.FLAKY_CALL_ID) {
      return json({ ...Object.values(fx.CALLS)[0], id: fx.FLAKY_CALL_ID, status: "couldnt_connect", verdict: null } as S["Call"]);
    }
    // The call started by POST /agents/{id}/test-call: the mock agent answers.
    if (params.id === fx.fixtureId("call", 901)) {
      return json({ ...Object.values(fx.CALLS)[0], id: fx.fixtureId("call", 901), status: "done" } as S["Call"]);
    }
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
  http.post(`${B}/locked-tests/:id/verify`, async ({ params, request }) => {
    if (params.id !== fx.LOCK_ID) return notFound("Locked test");
    const body = (await request.json()) as S["VerifyRequest"];
    const id = fx.fixtureId("ver", 2 + verifications.size);
    verifications.set(id, { versionId: body.agent_version_id, polls: 0 });
    return json(verificationFor(id, false)!, 202);
  }),
  http.get(`${B}/verifications/:id`, ({ params }) => {
    if (params.id === fx.VERIFY_ID) return json(fx.VERIFICATION);
    const v = verificationFor(String(params.id), true);
    return v ? json(v) : notFound("Verification");
  }),

  // public
  http.post(`${B}/public/heckle-me`, async ({ request }) => {
    const body = (await request.json()) as S["PublicHeckleRequest"];
    if (isBlockedNumber(body.phone_number)) return json(BLOCKED, 422);
    // Magic endings let tests and the demo reach each contract error.
    if (body.phone_number.endsWith("0429")) {
      return json(fx.errorBody("rate_limited", "Too many heckles from this number. Try again later.", { retry_after_seconds: 90 } as never), 429);
    }
    if (body.phone_number.endsWith("0403")) return json(fx.errorBody("not_authorised_number", "We can't confirm you may test this number"), 403);
    return json(fx.PUBLIC_HECKLE, 202);
  }),
  http.get(`${B}/r/:token`, ({ params }) => (params.token === fx.SHARE_TOKEN ? json(fx.REPORT) : notFound("Report card"))),

  // webhooks (called by Twilio, never by the app; mocked for completeness)
  http.post(`${B}/twilio/status`, () => json({ accepted: true })),
  http.post(`${B}/twilio/recording`, () => json({ accepted: true })),
];
