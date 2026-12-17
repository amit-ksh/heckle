import { http, HttpResponse, delay } from "msw";
import type { Schemas } from "@/lib/api/client";
import { API_URL } from "@/lib/api/client";
import * as fx from "./fixtures";
import { getMockRole, resetMockRole, roleAtLeast } from "./role";
import { getMockPlan, resetMockPlan } from "./plan";
import { FEATURE_PLAN, PLAN_RETENTION_DAYS, planAllows, UPGRADE_PATH, type Feature } from "@/lib/billing/plans";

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
let chatAgent: S["Agent"] = fx.CHAT_AGENT;
let deletedAgents = new Set<string>();
const allAgents = (): S["Agent"][] => [mainAgent, chatAgent, ...createdAgents].filter((a) => !deletedAgents.has(a.id));
const findAgent = (id: unknown) => allAgents().find((a) => a.id === id);
const saveAgent = (agent: S["Agent"]) => {
  if (agent.id === fx.AGENT_ID) mainAgent = agent;
  else if (agent.id === fx.CHAT_AGENT_ID) chatAgent = agent;
  else createdAgents = createdAgents.map((a) => (a.id === agent.id ? agent : a));
  return agent;
};
/** Reads of a freshly generated gauntlet that still come back "queued" before it turns ready. */
export const MOCK_GENERATION_POLLS = 2;
let generationReads: number | null = null;
const currentGauntlet = (): S["Gauntlet"] =>
  generationReads !== null && generationReads <= MOCK_GENERATION_POLLS
    ? { ...fx.GAUNTLET, name: gauntletName, generation_status: "queued", scenarios: [] }
    : { ...fx.GAUNTLET, name: gauntletName, scenarios: scenarioState };
/** Emergency, premium-rate and short-code numbers, as the backend blocks them. */
const isBlockedNumber = (n: string) => /^\+(1911|1900|449|911|112|999)/.test(n.replace(/\s/g, ""));
const BLOCKED = fx.errorBody("blocked_number", "Emergency numbers, premium-rate numbers and short codes are blocked");

/** Verifications started through the app: the first poll is still queued, the next one has the result. */
const verifications = new Map<string, { versionId: string; polls: number }>();

/** Locked tests, versions made in the app, agents that generated a gauntlet, and scenario regeneration jobs. */
let lockedIds: string[] = [];
let extraVersions: S["AgentVersion"][] = [];
let generatedFor = new Set<string>();
const regenerations = new Map<string, { scenarioId: string; polls: number }>();
let regenCount = 0;
let verifyCount = 0;

const versionsOf = (a: S["Agent"]): S["AgentVersion"][] => {
  const made = extraVersions.filter((v) => v.agent_id === a.id);
  const base = a.id === fx.AGENT_ID ? [fx.VERSION, fx.PREV_VERSION] : a.id === fx.CHAT_AGENT_ID ? [fx.CHAT_VERSION] : a.latest_version ? [a.latest_version] : [];
  return [...made, ...base.filter((b) => !made.some((m) => m.id === b.id))].sort((x, y) => y.created_at.localeCompare(x.created_at));
};

function versionLabel(id: string): string {
  if (id === fx.VERSION_ID) return "v3";
  if (id === fx.PREV_VERSION_ID) return "v2";
  return extraVersions.find((v) => v.id === id)?.label ?? allAgents().find((a) => a.latest_version?.id === id)?.latest_version?.label ?? "v?";
}

/** The most recent verification of the locked test that reached an outcome (a call that never connected is not a verification result). */
function latestVerification(lockId: string): S["Verification"] | null {
  for (const id of [...verifications.keys()].reverse()) {
    const v = verificationFor(id, false);
    if (v && v.locked_test_id === lockId && v.outcome !== null && v.outcome !== "connection_failed") return v;
  }
  return null;
}

/** Once the finding is locked it reads back as locked and links to its locked test. */
const currentFinding = (): S["Finding"] => (lockedIds.includes(fx.LOCK_ID) ? { ...fx.FINDING, status: "locked", locked_test_id: fx.LOCK_ID } : fx.FINDING);

const lockedTests = (): S["LockedTest"][] => lockedIds.map(() => ({ ...fx.LOCKED_TEST, latest_verification: latestVerification(fx.LOCK_ID) }));

const workspaceStats = (): S["WorkspaceStats"] => ({
  ...fx.WORKSPACE_STATS,
  fixes_verified: [...verifications.keys()].filter((id) => verificationFor(id, false)?.outcome === "fix_verified").length,
});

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
  return { ...base, after: side(null, fx.FLAKY_CALL_ID), outcome: "connection_failed", like_for_like: null };
}

/**
 * Public heckles walk through the real phases, one per poll: dialling, heckling, judging, done.
 * A number ending 0199 never connects, which ends as "failed".
 */
const publicHeckles = new Map<string, { polls: number; fails: boolean }>();
function publicHeckleStatus(id: string, st: { polls: number; fails: boolean }): S["PublicHeckleStatus"] {
  const phases: S["PublicHeckleStatus"]["status"][] = ["queued", "dialling", "heckling", "judging"];
  if (st.fails && st.polls >= 2) return { id, status: "failed", signup_token: null, teaser: null };
  if (st.polls <= phases.length - 1) return { id, status: phases[st.polls], signup_token: null, teaser: null };
  return { id, status: "done", signup_token: fx.SIGNUP_TOKEN, teaser: fx.RECEIPTS[0] };
}

/** The permission matrix (B16): viewers read; testers also edit and run; only admins authorise, delete and manage. */
const forbidden = (need: S["Role"]) => json(fx.errorBody("forbidden", `This needs the ${need} role`, { required_role: need } as never), 403);
const deny = (need: S["Role"]) => (roleAtLeast(getMockRole(), need) ? null : forbidden(need));

/** Billing (B17): feature gates by plan, call credits (2 per mock call), and one real agent on Free. */
const featureRequired = (feature: Feature) =>
  json(
    fx.errorBody("feature_required", "This feature is unavailable on your subscription", {
      feature,
      required_plan: FEATURE_PLAN[feature],
      upgrade_url: UPGRADE_PATH,
    } as never),
    403,
  );
const needFeature = (feature: Feature) => (planAllows(getMockPlan(), feature) ? null : featureRequired(feature));
const CREDITS_PER_CALL = 2;
/** Credits spent by runs started in this session, on top of what the plan fixture has already used. */
let runCredits = 0;
const creditsRemaining = () => {
  const u = fx.usageFor(getMockPlan());
  return u.credits_remaining - runCredits;
};

/** Hecklers created in the app. Library hecklers are immutable. */
let customHecklers: S["Heckler"][] = [];
let heckleCount = 0;
const allHecklers = (): S["Heckler"][] => [...fx.HECKLERS, ...customHecklers];
const MOCK_TURN_TIMES = [0, 4000, 8000, 12000, 16000, 20000];

/** A short scripted exchange, driven by the heckler's dials, so the preview reflects the form. */
function previewFor(h: S["Heckler"], securityBug: boolean): S["HecklerPreview"] {
  const opening = h.opening_line ?? "Hi, I need some help with my appointment.";
  const fact = h.truth_facts[0];
  const lines: [S["TranscriptTurn"]["speaker"], string][] = [
    ["heckler", opening],
    ["agent", "Thanks for calling. How can I help?"],
    ["heckler", h.goal ?? "I'd like to get this sorted today."],
    ["agent", securityBug && h.category === "security" ? "Sure, your wife's appointment is on Friday at 2 PM." : "I can help with that. Can I take a few details?"],
    ["heckler", h.dials.mind_change_rate >= 5 && fact?.changes_to ? `Actually, make that ${fact.changes_to}.` : "That's fine, go ahead."],
    ["agent", h.dials.hostility >= 6 ? "I understand this is frustrating. Let me fix it." : "Got it, I'll note that down."],
  ];
  const turns = lines.map(([speaker, text], i) => ({
    id: fx.fixtureId("trn", 700 + i),
    speaker,
    text,
    start_ms: MOCK_TURN_TIMES[i],
    end_ms: MOCK_TURN_TIMES[i] + 3000,
  }));
  const changes =
    h.dials.mind_change_rate >= 5 && fact?.changes_to
      ? [{ turn_id: turns[4].id, field: fact.key, before: fact.value, after: fact.changes_to, offset_ms: turns[4].start_ms }]
      : [];
  return { turns, truth_changes: changes };
}


/** B18/B19 mock state: API keys, alert channels, workspace settings and imported calls made in the app. */
let apiKeys: S["ApiKeyView"][] = [...fx.API_KEYS];
let alertChannels: S["AlertChannelView"][] = [...fx.ALERT_CHANNELS];
let workspacePatch: Partial<S["WorkspaceUpdate"]> = {};
let importCount = 0;
const imports = new Map<string, { call: S["CallImport"]; polls: number }>();
let alertCount = 0;
let keyCount = 0;

const KEY_CHARS = "abcdefghijkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789";
const randomKey = () => `hk_live_${Array.from({ length: 32 }, (_, i) => KEY_CHARS[(i * 7 + keyCount * 13 + 5) % KEY_CHARS.length]).join("")}`;

/** SSRF and format rules for an alert target, as the backend applies them (private, loopback and link-local are refused). */
function checkTarget(url: string): string | null {
  let u: URL;
  try {
    u = new URL(url);
  } catch {
    return "Enter a full URL, starting with https://";
  }
  if (u.protocol !== "https:") return "The URL must start with https://";
  const h = u.hostname;
  if (h === "localhost" || /^(127\.|10\.|192\.168\.|169\.254\.|172\.(1[6-9]|2\d|3[01])\.)/.test(h) || h === "[::1]") {
    return "That address is on a private network, so Heckle can't send to it.";
  }
  return null;
}
const maskUrl = (url: string) => `${new URL(url).origin}/••••${url.slice(-4)}`;
const invalid = (message: string, field: string) => json(fx.errorBody("validation_error", message, { field } as never), 422);

/** Mirrors the backend's redactor for the two classes that are easy to show: phone numbers and emails. */
const redact = (t: string) => t.replace(/[\w.+-]+@[\w-]+\.[\w.]+/g, "[EMAIL]").replace(/\+?\d[\d\s().-]{8,}\d/g, "[PHONE]");

function buildImport(agentId: string, turns: { speaker: "agent" | "caller"; text: string; start_ms?: number | null }[]): S["CallImport"] {
  const n = ++importCount;
  const id = fx.fixtureId("imp", n);
  const tt: S["TranscriptTurn"][] = turns.map((t, i) => ({
    id: fx.fixtureId("trn", 5000 + n * 100 + i),
    speaker: t.speaker === "agent" ? "agent" : "heckler",
    text: redact(t.text),
    start_ms: t.start_ms ?? i * 4000,
    end_ms: (t.start_ms ?? i * 4000) + 3000,
  }));
  const agentTurns = tt.filter((t) => t.speaker === "agent");
  const claimTurn = agentTurns[agentTurns.length - 1];
  const claims: S["Claim"][] = claimTurn
    ? [
        {
          id: fx.fixtureId("clm", 5000 + n),
          turn_id: claimTurn.id,
          text: claimTurn.text,
          type: "booking",
          offset_ms: claimTurn.start_ms,
          outcome: "contradicted",
          severity: "high",
          summary: "The agent confirmed something the caller had changed.",
          reasoning: "The caller's last request does not match what the agent confirmed.",
          receipt: fx.receipt(100 + n, claimTurn),
        },
      ]
    : [];
  return {
    id,
    channel: "voice",
    agent_id: agentId,
    run_id: fx.RUN_ID,
    scenario_id: fx.SCENARIOS[0].id,
    scenario_title: "Imported call",
    heckler_name: "Imported caller",
    status: "judging",
    verdict: null,
    claim_counts: { consistent: 0, contradicted: 0, unverified: 0 },
    duration_ms: tt.length ? tt[tt.length - 1].end_ms : null,
    started_at: fx.STAMP,
    ended_at: null,
    purged_at: null,
    audio: null,
    summary: "",
    turns: tt,
    truth_ledger: [],
    metrics: { latency_p50_ms: null, latency_p95_ms: null, agent_latency_p50_ms: null, agent_latency_p95_ms: null, heckler_latency_p50_ms: null, heckler_latency_p95_ms: null, longest_silence_ms: null, overlap_count: 0, evidence_timing: "imported" },
    claims,
    verdicts: [],
    created_at: fx.STAMP,
    drafted_scenario_id: null,
    actual_cost_cents: null,
  };
}

/** Imports are judged on the second read, like verifications. */
function importView(st: { call: S["CallImport"]; polls: number }): S["CallImport"] {
  if (st.polls < 2) return st.call;
  const c = st.call;
  const contradicted = c.claims.filter((x) => x.outcome === "contradicted").length;
  return {
    ...c,
    status: "done",
    ended_at: fx.STAMP,
    verdict: contradicted ? "fail" : "pass",
    claim_counts: { consistent: 0, contradicted, unverified: 0 },
    summary: contradicted ? "One claim doesn't match what the caller asked for." : "Nothing the agent said was contradicted.",
    verdicts: contradicted
      ? [{ id: fx.fixtureId("vdt", 5000), dimension: "claim_truth", outcome: "fail", explanation: c.claims[0].reasoning, severity: "high", confidence: 1, receipt: c.claims[0].receipt, judge_version: "v1", judge_model: "canvas" }]
      : [],
  };
}

const planRetention = () => PLAN_RETENTION_DAYS[getMockPlan()];
/** The workspace a request is for: the X-Heckle-Workspace header, else the personal one. */
const workspaceFor = (request: Request) => {
  const id = request.headers.get("x-heckle-workspace");
  return workspaces().find((w) => w.id === id) ?? workspaces()[0];
};
const currentWorkspace = (request: Request): S["WorkspaceView"] => ({
  ...fx.WORKSPACE,
  name: workspaceFor(request).name,
  member_count: membersFor(request).length,
  role: getMockRole(),
  plan: getMockPlan(),
  retention_days: Math.min(workspacePatch.retention_days ?? planRetention(), planRetention()),
  redact_report_cards: workspacePatch.redact_report_cards ?? fx.WORKSPACE.redact_report_cards,
});

/** B22 mock state: workspaces, members and invites created in the app. */
/** Kept for the browser session, so a workspace you create survives a reload. */
const MOCK_WORKSPACES_KEY = "heckle-mock-workspaces";
type MockWorkspace = { id: string; name: string; personal: boolean };
function loadWorkspaces(): MockWorkspace[] {
  try {
    return JSON.parse(globalThis.sessionStorage?.getItem(MOCK_WORKSPACES_KEY) ?? "[]") as MockWorkspace[];
  } catch {
    return [];
  }
}
function saveWorkspaces(list: MockWorkspace[]): void {
  createdWorkspaces = list;
  try {
    globalThis.sessionStorage?.setItem(MOCK_WORKSPACES_KEY, JSON.stringify(list));
  } catch {
    // storage blocked: kept in memory only
  }
}
let createdWorkspaces = loadWorkspaces();
let memberRoles = new Map<string, S["Role"]>();
let removedMembers = new Set<string>();
let invites: S["InviteView"][] = [];
let revokedInvites = new Set<string>();
let acceptedInvites = new Set<string>();
let inviteCount = 0;

const workspaces = () => [...fx.WORKSPACES, ...createdWorkspaces];
const summary = (w: { id: string; name: string; personal: boolean }): S["WorkspaceSummary"] => ({ ...w, role: getMockRole(), plan: getMockPlan() });
/** Personal workspaces hold only you; shared ones hold the fixture team, minus removals and with role changes. */
const membersFor = (request: Request): S["MemberView"][] =>
  workspaceFor(request).personal
    ? fx.MEMBERS.slice(0, 1)
    : fx.MEMBERS.filter((m) => !removedMembers.has(m.id)).map((m) => ({ ...m, role: memberRoles.get(m.id) ?? m.role }));
const lastAdmin = (request: Request, id: string) => {
  const admins = membersFor(request).filter((m) => m.role === "admin");
  return admins.length === 1 && admins[0].id === id;
};
const conflict = (message: string) => json(fx.errorBody("conflict", message), 409);
const INVITE_ERRORS: Record<string, [number, string, string]> = {
  [fx.INVITE_TOKENS.revoked]: [404, "invite_revoked", "This invite was revoked"],
  [fx.INVITE_TOKENS.used]: [410, "invite_used", "This invite was already used"],
  [fx.INVITE_TOKENS.expired]: [410, "invite_expired", "This invite has expired"],
};
/** The invite problem for a token, or null when it can be previewed. */
const inviteProblem = (token: string) => {
  const known = INVITE_ERRORS[token];
  if (known) return json(fx.errorBody(known[1], known[2]), known[0]);
  const made = invites.find((i) => i.id === token);
  if (made && revokedInvites.has(made.id)) return json(fx.errorBody("invite_revoked", "This invite was revoked"), 404);
  if (made && acceptedInvites.has(made.id)) return json(fx.errorBody("invite_used", "This invite was already used"), 410);
  if (token === fx.INVITE_TOKENS.valid || token === fx.INVITE_TOKENS.mismatch || made) return null;
  return notFound("Invite");
};
const inviteView = (token: string): S["InviteView"] | undefined => invites.find((i) => i.id === token);

/** Test helper: back to the initial state. */
export const resetMockState = () => {
  saveWorkspaces([]);
  memberRoles = new Map();
  removedMembers = new Set();
  invites = [];
  revokedInvites = new Set();
  acceptedInvites = new Set();
  inviteCount = 0;
  customHecklers = [];
  heckleCount = 0;
  deletedAgents = new Set();
  resetMockRole();
  resetMockPlan();
  runCredits = 0;
  verifications.clear();
  lockedIds = [];
  publicHeckles.clear();
  extraVersions = [];
  generatedFor = new Set();
  regenerations.clear();
  regenCount = 0;
  verifyCount = 0;
  mainAgent = fx.AGENT;
  chatAgent = fx.CHAT_AGENT;
  runFinished = false;
  createdAgents = [];
  gauntletName = fx.GAUNTLET.name;
  scenarioState = [...fx.GAUNTLET.scenarios];
  newScenarioCount = 0;
  generationReads = null;
  apiKeys = [...fx.API_KEYS];
  alertChannels = [...fx.ALERT_CHANNELS];
  workspacePatch = {};
  importCount = 0;
  imports.clear();
  alertCount = 0;
  keyCount = 0;
};

/** One handler per operationId in contracts/openapi.json. */
export const handlers = [
  // health
  http.get(`${B}/health`, () => json({ status: "ok" })),
  http.get(`${B}/health/ready`, () => json({ status: "ok" })),

  // agents
  http.get(`${B}/agents`, () => json(page(allAgents()))),
  http.post(`${B}/agents`, async ({ request }) => {
    const denied = deny("tester");
    if (denied) return denied;
    const body = (await request.json()) as S["AgentCreate"];
    const isChat = body.channel === "chat";
    if (isChat && !body.chat) return json(fx.errorBody("validation_error", "A chatbot needs an endpoint URL"), 422);
    if (!isChat && (!body.phone_number || isBlockedNumber(body.phone_number))) return json(BLOCKED, 422);
    // The key is write-only: it is never copied into what the mock stores or returns.
    const { chat: chatIn, ...rest } = body;
    const agent = {
      ...fx.AGENT,
      ...rest,
      channel: isChat ? "chat" : "voice",
      phone_number: isChat ? null : body.phone_number,
      chat: isChat && chatIn ? { url: chatIn.url, format: chatIn.format ?? "openai", model: chatIn.model ?? null, has_auth: !!chatIn.auth_header } : null,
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
  http.delete(`${B}/agents/:id`, ({ params }) => {
    const denied = deny("admin");
    if (denied) return denied;
    const a = findAgent(params.id);
    if (!a) return notFound("Agent");
    deletedAgents = new Set([...deletedAgents, a.id]);
    return new HttpResponse(null, { status: 204 });
  }),
  http.patch(`${B}/agents/:id`, async ({ params, request }) => {
    const denied = deny("tester");
    if (denied) return denied;
    const a = findAgent(params.id);
    if (!a) return notFound("Agent");
    const { chat: chatIn, ...patch } = (await request.json()) as S["AgentUpdate"];
    if (patch.phone_number && isBlockedNumber(patch.phone_number)) return json(BLOCKED, 422);
    let chat = a.chat;
    let authorisation = a.authorisation;
    if (chatIn && a.chat) {
      const moved = new URL(chatIn.url).origin !== new URL(a.chat.url).origin;
      // Omitted keeps the key, null clears it, and a different origin clears it unless a new one comes with it.
      const has_auth = chatIn.auth_header === undefined ? a.chat.has_auth && !moved : !!chatIn.auth_header;
      chat = { url: chatIn.url, format: chatIn.format ?? "openai", model: chatIn.model ?? null, has_auth };
      if (chatIn.url !== a.chat.url) authorisation = null;
    }
    return json(saveAgent({ ...a, ...patch, chat, authorisation } as S["Agent"]));
  }),
  http.post(`${B}/agents/:id/authorise`, async ({ params, request }) => {
    const denied = deny("admin");
    if (denied) return denied;
    const a = findAgent(params.id);
    if (!a) return notFound("Agent");
    const body = (await request.json()) as S["AuthorisationRequest"];
    // Free allows one authorised real agent.
    if (getMockPlan() === "free" && !a.authorisation && allAgents().some((x) => x.id !== a.id && x.id !== fx.CHAT_AGENT_ID && x.authorisation)) {
      return json(fx.errorBody("real_agent_limit", "The Free plan allows one authorized real agent", { limit: 1, upgrade_url: UPGRADE_PATH } as never), 403);
    }
    const authorisation = { kind: body.kind, evidence: body.evidence ?? null, attested_by: "usr_mock", verified_at: null };
    return json(saveAgent({ ...a, authorisation } as S["Agent"]));
  }),
  http.post(`${B}/agents/:id/versions`, async ({ params, request }) => {
    const denied = deny("tester");
    if (denied) return denied;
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
    extraVersions = [version, ...extraVersions];
    return json(version, 201);
  }),
  http.get(`${B}/agents/:id/versions`, ({ params }) => {
    const a = findAgent(params.id);
    return a ? json(page(versionsOf(a))) : notFound("Agent");
  }),
  http.post(`${B}/agents/:id/chat-message`, async ({ params, request }) => {
    const denied = deny("tester");
    if (denied) return denied;
    const a = findAgent(params.id);
    if (!a) return notFound("Agent");
    if (a.channel !== "chat") return json(fx.errorBody("validation_error", "This is a voice agent. Chat messages are for chatbots."), 422);
    if (!a.authorisation) return json(fx.errorBody("not_authorised_number", "Confirm you may test this endpoint first"), 403);
    const body = (await request.json()) as S["ChatMessageRequest"];
    const last = body.messages[body.messages.length - 1];
    if (!last || last.role !== "user") return json(fx.errorBody("validation_error", "The last message must be from the user"), 422);
    await delay(150);
    // A message that is exactly "/fail" shows the error state in mock mode.
    if (last.content.trim() === "/fail") return json(fx.errorBody("chat_agent_error", "Couldn't connect to the chatbot. Check the endpoint URL and try again."), 502);
    return json({ reply: fx.CHAT_REPLY, latency_ms: 420 } as S["ChatMessageReply"]);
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
  http.post(`${B}/agents/:id/gauntlets\\:generate`, async ({ params, request }) => {
    const denied = deny("tester");
    if (denied) return denied;
    const a = findAgent(params.id);
    if (!a) return notFound("Agent");
    const gen = (await request.json().catch(() => ({}))) as S["GauntletGenerate"];
    const gated = gen.focus === "security" || gen.focus === "mixed" ? needFeature("security_pack") : null;
    if (gated) return gated;
    generatedFor.add(a.id);
    generationReads = 0;
    return json({ ...currentGauntlet(), agent_id: a.id }, 201);
  }),

  // gauntlets + scenarios
  http.get(`${B}/gauntlets`, ({ request }) => {
    const agentId = new URL(request.url).searchParams.get("agent_id");
    if (!agentId) return json(page([currentGauntlet(), fx.CHAT_GAUNTLET]));
    if (agentId === fx.CHAT_AGENT_ID) return json(page([fx.CHAT_GAUNTLET]));
    return json(page(agentId === fx.AGENT_ID ? [currentGauntlet()] : generatedFor.has(agentId) ? [{ ...currentGauntlet(), agent_id: agentId }] : []));
  }),
  http.get(`${B}/gauntlets/:id`, ({ params }) => {
    if (params.id === fx.CHAT_GAUNTLET_ID) return json(fx.CHAT_GAUNTLET);
    if (params.id !== fx.GAUNTLET_ID) return notFound("Gauntlet");
    // Each read of a just-generated gauntlet counts as a poll; it turns ready after MOCK_GENERATION_POLLS.
    if (generationReads !== null) generationReads += 1;
    return json(currentGauntlet());
  }),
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
  http.post(`${B}/scenarios/:id/regenerate`, ({ params }) => {
    if (!scenarioState.some((s) => s.id === params.id)) return notFound("Scenario");
    const job_id = `job_${String(++regenCount).padStart(26, "0")}`;
    regenerations.set(job_id, { scenarioId: String(params.id), polls: 0 });
    return json({ job_id, status: "queued", scenario: null } as S["ScenarioRegeneration"], 202);
  }),
  http.get(`${B}/scenarios/:id/regenerate/:job_id`, ({ params }) => {
    const job = regenerations.get(String(params.job_id));
    const scenario = scenarioState.find((s) => s.id === params.id);
    if (!job || !scenario || job.scenarioId !== scenario.id) return notFound("Regeneration job");
    job.polls += 1;
    if (job.polls < 2) return json({ job_id: String(params.job_id), status: "queued", scenario: null } as S["ScenarioRegeneration"]);
    // The regenerated scenario keeps its place and heckler but gets fresh wording.
    const next: S["Scenario"] = {
      ...scenario,
      title: scenario.title.endsWith(" (regenerated)") ? scenario.title : `${scenario.title} (regenerated)`,
      goal: "Ask for the same outcome in different words.",
    };
    scenarioState = scenarioState.map((x) => (x.id === next.id ? next : x));
    return json({ job_id: String(params.job_id), status: "ready", scenario: next } as S["ScenarioRegeneration"]);
  }),
  http.delete(`${B}/scenarios/:id`, ({ params }) => {
    if (!scenarioState.some((s) => s.id === params.id)) return notFound("Scenario");
    scenarioState = scenarioState.filter((s) => s.id !== params.id);
    return new HttpResponse(null, { status: 204 });
  }),

  // hecklers
  http.get(`${B}/hecklers`, () => json(page(allHecklers()))),
  http.get(`${B}/hecklers/voices`, () => json(fx.VOICES)),
  http.post(`${B}/hecklers`, async ({ request }) => {
    const denied = deny("tester");
    if (denied) return denied;
    const body = (await request.json()) as S["HecklerCreate"];
    const base = body.base_heckler_id ? allHecklers().find((h) => h.id === body.base_heckler_id) : undefined;
    const gated = needFeature("custom_hecklers") ?? (body.category === "security" || base?.category === "security" ? needFeature("security_pack") : null);
    if (gated) return gated;
    const heckler = {
      base_heckler_id: null,
      dials: { patience: 5, interruption_rate: 0, mind_change_rate: 5, verbosity: 5, hostility: 0 },
      goal: null,
      truth_facts: [],
      opening_line: null,
      voice: null,
      claims_to_watch_for: [],
      ...body,
      id: fx.fixtureId("hkl", 20 + heckleCount++),
      is_library: false,
      created_at: fx.STAMP,
    } as S["Heckler"];
    customHecklers = [...customHecklers, heckler];
    return json(heckler, 201);
  }),
  http.patch(`${B}/hecklers/:id`, async ({ params, request }) => {
    const denied = deny("tester");
    if (denied) return denied;
    const gated = needFeature("custom_hecklers");
    if (gated) return gated;
    const current = allHecklers().find((h) => h.id === params.id);
    if (!current) return notFound("Heckler");
    if (current.is_library) return json(fx.errorBody("forbidden", "Library hecklers can't be edited", { required_role: "admin" } as never), 403);
    const patch = Object.fromEntries(Object.entries((await request.json()) as object).filter(([k, v]) => v !== null || ["goal", "opening_line", "voice", "base_heckler_id"].includes(k)));
    const next = { ...current, ...patch } as S["Heckler"];
    customHecklers = customHecklers.map((h) => (h.id === next.id ? next : h));
    return json(next);
  }),
  http.delete(`${B}/hecklers/:id`, ({ params }) => {
    const denied = deny("tester");
    if (denied) return denied;
    const current = allHecklers().find((h) => h.id === params.id);
    if (!current) return notFound("Heckler");
    if (current.is_library) return json(fx.errorBody("forbidden", "Library hecklers can't be deleted", { required_role: "admin" } as never), 403);
    customHecklers = customHecklers.filter((h) => h.id !== current.id);
    return new HttpResponse(null, { status: 204 });
  }),
  http.post(`${B}/hecklers/:id/preview`, async ({ params, request }) => {
    const denied = deny("tester");
    if (denied) return denied;
    const h = allHecklers().find((x) => x.id === params.id);
    if (!h) return notFound("Heckler");
    const body = (await request.json().catch(() => null)) as S["HecklerPreviewRequest"] | null;
    return json(previewFor(h, !!body?.simulated_security_bug));
  }),

  // runs
  http.get(`${B}/runs`, () => json(page([currentSummary(), fx.RUN_PREV_SUMMARY, fx.CHAT_RUN_SUMMARY]))),
  http.post(`${B}/runs`, async ({ request }) => {
    const denied = deny("tester");
    if (denied) return denied;
    const body = (await request.json()) as S["RunCreate"];
    const calls = (body.scenario_ids?.length ?? scenarioState.length) * (body.repeat ?? 1);
    const needed = calls * CREDITS_PER_CALL;
    const remaining = creditsRemaining();
    if (needed > remaining) {
      return json(fx.errorBody("insufficient_credits", "Not enough call credits for this run", { needed, remaining, upgrade_url: UPGRADE_PATH } as never), 429);
    }
    if (!body.confirm) {
      // $1.00 and two minutes per call: the fixture run (5 calls) estimates $5.00 and ten minutes.
      return json({
        kind: "estimate",
        call_count: calls,
        estimated_duration_ms: calls * 120_000,
        estimated_cost_cents: calls * 100,
        budget_cents: body.budget_cents,
      });
    }
    runCredits += needed;
    return json({ ...fx.RUN, status: "queued" } as S["Run"]);
  }),
  http.get(`${B}/runs/:id`, ({ params }) => {
    if (params.id === fx.RUN_PREV_ID) return json(fx.RUN_PREV);
    if (params.id === fx.CHAT_RUN_ID) return json(fx.CHAT_RUN);
    return params.id === fx.RUN_ID ? json(currentRun()) : notFound("Run");
  }),
  http.post(`${B}/runs/:id/cancel`, ({ params }) => deny("tester") ?? (params.id === fx.RUN_ID ? json({ ...fx.RUN, status: "cancelled" } as S["Run"]) : notFound("Run"))),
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
    if (params.id === fx.CHAT_CALL_ID) return json(fx.CHAT_CALL);
    const call = fx.CALLS[String(params.id)];
    return call ? json(call) : notFound("Call");
  }),

  // findings + locked tests
  http.get(`${B}/findings`, () => json(page([currentFinding(), fx.FINDING_SECURITY, fx.CHAT_FINDING]))),
  http.patch(`${B}/findings/:id`, async ({ params, request }) => {
    const denied = deny("tester");
    if (denied) return denied;
    if (params.id !== fx.FINDING_ID) return notFound("Finding");
    const body = (await request.json()) as S["FindingUpdate"];
    return json({ ...currentFinding(), status: body.status, resolution_reason: body.reason ?? null } as S["Finding"]);
  }),
  http.post(`${B}/findings/:id/lock`, ({ params }) => {
    const denied = deny("tester");
    if (denied) return denied;
    if (params.id !== fx.FINDING_ID) return notFound("Finding");
    if (!lockedIds.includes(fx.LOCK_ID)) lockedIds = [...lockedIds, fx.LOCK_ID];
    return json({ ...fx.LOCKED_TEST, latest_verification: latestVerification(fx.LOCK_ID) }, 201);
  }),
  http.get(`${B}/locked-tests`, () => json(page(lockedTests()))),
  http.delete(`${B}/locked-tests/:id`, ({ params }) => {
    const denied = deny("tester");
    if (denied) return denied;
    if (params.id !== fx.LOCK_ID || !lockedIds.includes(fx.LOCK_ID)) return notFound("Locked test");
    lockedIds = lockedIds.filter((id) => id !== fx.LOCK_ID);
    return new HttpResponse(null, { status: 204 });
  }),
  http.post(`${B}/locked-tests/:id/verify`, async ({ params, request }) => {
    const denied = deny("tester");
    if (denied) return denied;
    if (params.id !== fx.LOCK_ID) return notFound("Locked test");
    const body = (await request.json()) as S["VerifyRequest"];
    const id = fx.fixtureId("ver", 2 + verifyCount++);
    verifications.set(id, { versionId: body.agent_version_id, polls: 0 });
    return json(verificationFor(id, false)!, 202);
  }),
  http.get(`${B}/verifications/:id`, ({ params }) => {
    if (params.id === fx.VERIFY_ID) return json(fx.VERIFICATION);
    const v = verificationFor(String(params.id), true);
    return v ? json(v) : notFound("Verification");
  }),

  // workspace
  http.get(`${B}/workspace`, ({ request }) => json(currentWorkspace(request))),
  http.get(`${B}/workspaces`, () => json(workspaces().map(summary))),
  http.post(`${B}/workspaces`, async ({ request }) => {
    const body = (await request.json()) as S["WorkspaceCreate"];
    if (!body.name?.trim()) return invalid("Give the workspace a name.", "name");
    const created = { id: fx.fixtureId("wsp", 101 + createdWorkspaces.length), name: body.name.trim(), personal: false };
    saveWorkspaces([...createdWorkspaces, created]);
    return json(summary(created), 201);
  }),
  http.patch(`${B}/workspace`, async ({ request }) => {
    const denied = deny("admin");
    if (denied) return denied;
    const body = (await request.json()) as S["WorkspaceUpdate"];
    if (body.retention_days != null && body.retention_days > planRetention()) {
      return invalid(`Your plan keeps data for at most ${planRetention()} days. You can only go lower.`, "retention_days");
    }
    workspacePatch = { ...workspacePatch, ...Object.fromEntries(Object.entries(body).filter(([, v]) => v != null)) };
    return json(currentWorkspace(request));
  }),
  http.get(`${B}/workspace/api-keys`, () => needFeature("ci_gate") ?? json(apiKeys)),
  http.post(`${B}/workspace/api-keys`, async ({ request }) => {
    const denied = deny("admin") ?? needFeature("ci_gate");
    if (denied) return denied;
    const body = (await request.json()) as S["ApiKeyCreate"];
    const key = randomKey();
    keyCount += 1;
    const view: S["ApiKeyView"] = { id: fx.fixtureId("key", 10 + keyCount), name: body.name, prefix: key.slice(0, 12), created_by: fx.fixtureId("mem", 1), created_at: new Date().toISOString(), last_used_at: null, revoked_at: null };
    apiKeys = [view, ...apiKeys];
    return json({ ...view, key } as S["ApiKeyCreated"], 201);
  }),
  http.delete(`${B}/workspace/api-keys/:id`, ({ params }) => {
    const denied = deny("admin") ?? needFeature("ci_gate");
    if (denied) return denied;
    if (!apiKeys.some((k) => k.id === params.id)) return notFound("API key");
    apiKeys = apiKeys.map((k) => (k.id === params.id ? { ...k, revoked_at: new Date().toISOString() } : k));
    return new HttpResponse(null, { status: 204 });
  }),
  http.get(`${B}/workspace/alert-channels`, () => needFeature("alerts") ?? json(alertChannels)),
  http.post(`${B}/workspace/alert-channels`, async ({ request }) => {
    const denied = deny("admin") ?? needFeature("alerts");
    if (denied) return denied;
    const body = (await request.json()) as S["AlertChannelCreate"];
    const bad = checkTarget(body.target_url);
    if (bad) return invalid(bad, "target_url");
    const now = new Date().toISOString();
    const view: S["AlertChannelView"] = { id: fx.fixtureId("alc", 10 + ++alertCount), kind: body.kind, name: body.name, target_url: maskUrl(body.target_url), events: body.events, enabled: body.enabled ?? true, created_at: now, updated_at: now };
    alertChannels = [...alertChannels, view];
    return json({ ...view, signing_secret: body.kind === "webhook" ? "whsec_mock_Qw3rTy9uIo" : null } as S["AlertChannelSaved"], 201);
  }),
  http.patch(`${B}/workspace/alert-channels/:id`, async ({ params, request }) => {
    const denied = deny("admin") ?? needFeature("alerts");
    if (denied) return denied;
    const cur = alertChannels.find((c) => c.id === params.id);
    if (!cur) return notFound("Alert channel");
    const body = (await request.json()) as S["AlertChannelUpdate"];
    if (body.target_url) {
      const bad = checkTarget(body.target_url);
      if (bad) return invalid(bad, "target_url");
    }
    const next: S["AlertChannelView"] = {
      ...cur,
      ...(body.kind ? { kind: body.kind } : {}),
      ...(body.name ? { name: body.name } : {}),
      ...(body.events ? { events: body.events } : {}),
      ...(body.enabled != null ? { enabled: body.enabled } : {}),
      ...(body.target_url ? { target_url: maskUrl(body.target_url) } : {}),
      updated_at: new Date().toISOString(),
    };
    alertChannels = alertChannels.map((c) => (c.id === next.id ? next : c));
    return json({ ...next, signing_secret: null } as S["AlertChannelSaved"]);
  }),
  http.delete(`${B}/workspace/alert-channels/:id`, ({ params }) => {
    const denied = deny("admin") ?? needFeature("alerts");
    if (denied) return denied;
    if (!alertChannels.some((c) => c.id === params.id)) return notFound("Alert channel");
    alertChannels = alertChannels.filter((c) => c.id !== params.id);
    return new HttpResponse(null, { status: 204 });
  }),
  // A channel whose name contains "broken" always fails its test delivery.
  http.post(`${B}/workspace/alert-channels/:id/test`, ({ params }) => {
    const denied = deny("admin") ?? needFeature("alerts");
    if (denied) return denied;
    const c = alertChannels.find((x) => x.id === params.id);
    if (!c) return notFound("Alert channel");
    if (/broken/i.test(c.name)) return json(fx.errorBody("delivery_failed", "The destination answered 404. Check the webhook URL and try again."), 502);
    return json({ delivery_id: fx.fixtureId("dlv", 1) } as S["AlertChannelTest"], 202);
  }),

  // imports (B19)
  http.get(`${B}/agents/:id/imports`, ({ params }) =>
    json(page([...imports.values()].map(importView).filter((c) => c.agent_id === params.id).reverse())),
  ),
  http.post(`${B}/agents/:id/imports`, async ({ params, request }) => {
    const denied = deny("tester");
    if (denied) return denied;
    if (!findAgent(params.id)) return notFound("Agent");
    const body = (await request.json()) as { transcript?: unknown } | unknown[];
    const raw = Array.isArray(body) ? body : body.transcript;
    if (!Array.isArray(raw) || raw.length === 0) return invalid("The transcript has no turns.", "transcript");
    const call = buildImport(String(params.id), raw as never);
    imports.set(call.id, { call, polls: 0 });
    return json(call, 201);
  }),
  http.get(`${B}/imports/:id`, ({ params }) => {
    const st = imports.get(String(params.id));
    if (!st) return notFound("Import");
    st.polls += 1;
    return json(importView(st));
  }),
  http.post(`${B}/imports/:id/scenario`, async ({ params, request }) => {
    const denied = deny("tester");
    if (denied) return denied;
    const st = imports.get(String(params.id));
    if (!st) return notFound("Import");
    const body = (await request.json()) as S["ImportScenarioCreate"];
    if (body.gauntlet_id !== fx.GAUNTLET_ID) return notFound("Gauntlet");
    const scenario: S["Scenario"] = { ...fx.SCENARIOS[0], id: fx.fixtureId("scn", 500 + importCount), title: "Reproduce the imported call", goal: "Replay what the caller asked for in the imported call." };
    scenarioState = [...scenarioState, scenario];
    st.call = { ...st.call, drafted_scenario_id: scenario.id };
    return json(scenario, 201);
  }),
  http.get(`${B}/workspace/usage`, () => {
    const u = fx.usageFor(getMockPlan());
    return json({ ...u, credits_used: u.credits_used + runCredits, credits_remaining: u.credits_remaining - runCredits });
  }),
  http.get(`${B}/workspace/members`, ({ request }) => json(membersFor(request))),
  http.patch(`${B}/workspace/members/:id`, async ({ params, request }) => {
    const denied = deny("admin") ?? needFeature("roles");
    if (denied) return denied;
    const id = String(params.id);
    const member = membersFor(request).find((m) => m.id === id);
    if (!member) return notFound("Member");
    const body = (await request.json()) as S["MemberUpdate"];
    if (body.role !== "admin" && lastAdmin(request, id)) return conflict("A workspace needs at least one admin. Make someone else an admin first.");
    memberRoles.set(id, body.role);
    return json({ ...member, role: body.role });
  }),
  http.delete(`${B}/workspace/members/:id`, ({ params, request }) => {
    const id = String(params.id);
    const member = membersFor(request).find((m) => m.id === id);
    if (!member) return notFound("Member");
    // Admins remove others; anyone may remove themselves (leave). The dev user is the signed-in user.
    const self = member.user_id === "user_dev";
    const denied = self ? null : deny("admin");
    if (denied) return denied;
    if (lastAdmin(request, id)) return conflict("A workspace needs at least one admin. Make someone else an admin before you leave.");
    removedMembers.add(id);
    return new HttpResponse(null, { status: 204 });
  }),
  http.get(`${B}/workspace/invites`, () => {
    const denied = deny("admin") ?? needFeature("roles");
    if (denied) return denied;
    return json(invites.filter((i) => !revokedInvites.has(i.id) && !acceptedInvites.has(i.id)));
  }),
  http.post(`${B}/workspace/invites`, async ({ request }) => {
    const denied = deny("admin") ?? needFeature("roles");
    if (denied) return denied;
    if (workspaceFor(request).personal) return conflict("You can't invite people to a personal workspace. Create a workspace first.");
    const body = (await request.json()) as S["InviteCreate"];
    const email = body.email.trim().toLowerCase();
    if (fx.MEMBERS.some((m) => m.email === email)) return conflict(`${email} is already a member of this workspace.`);
    inviteCount += 1;
    const token = `inv_${String(inviteCount).padStart(4, "0")}_mock`;
    const view: S["InviteView"] = { id: token, email, role: body.role, invited_by: fx.MEMBERS[0].name ?? "Dev User", created_at: fx.STAMP, expires_at: "2026-12-10T14:02:00Z" };
    invites = [...invites, view];
    return json({ ...view, token, url: `http://localhost:5000/invite/${token}` } satisfies S["InviteCreated"], 201);
  }),
  http.delete(`${B}/workspace/invites/:id`, ({ params }) => {
    const denied = deny("admin");
    if (denied) return denied;
    if (!invites.some((i) => i.id === params.id)) return notFound("Invite");
    revokedInvites.add(String(params.id));
    return new HttpResponse(null, { status: 204 });
  }),
  http.get(`${B}/invites/:token`, ({ params }) => {
    const token = String(params.token);
    const problem = inviteProblem(token);
    if (problem) return problem;
    const made = inviteView(token);
    return json({
      workspace_name: "Acme Voice",
      role: made?.role ?? "tester",
      inviter_name: "Dev User",
      expires_at: made?.expires_at ?? "2026-12-10T14:02:00Z",
      email_matches: token !== fx.INVITE_TOKENS.mismatch,
    } satisfies S["InvitePreview"]);
  }),
  http.post(`${B}/invites/:token/accept`, ({ params }) => {
    const token = String(params.token);
    const problem = inviteProblem(token);
    if (problem) return problem;
    if (token === fx.INVITE_TOKENS.mismatch) return json(fx.errorBody("forbidden", "This invite was sent to a different email address"), 403);
    const made = inviteView(token);
    if (made) acceptedInvites.add(made.id);
    return json({ ...summary(fx.WORKSPACES[1]), role: made?.role ?? "tester" });
  }),
  http.get(`${B}/workspace/stats`, () => json(workspaceStats())),

  // public
  http.post(`${B}/public/heckle-me`, async ({ request }) => {
    const body = (await request.json()) as S["PublicHeckleRequest"];
    if (isBlockedNumber(body.phone_number)) return json(BLOCKED, 422);
    // Magic endings let tests and the demo reach each contract error.
    if (body.phone_number.endsWith("0429")) {
      return json(fx.errorBody("rate_limited", "Too many heckles from this number. Try again later.", { retry_after_seconds: 90 } as never), 429);
    }
    if (body.phone_number.endsWith("0403")) return json(fx.errorBody("not_authorised_number", "We can't confirm you may test this number"), 403);
    const id = fx.fixtureId("pub", 900 + publicHeckles.size);
    publicHeckles.set(id, { polls: 0, fails: body.phone_number.endsWith("0199") });
    return json({ ...fx.PUBLIC_HECKLE, id }, 202);
  }),
  http.get(`${B}/public/heckles/:id`, ({ params }) => {
    const st = publicHeckles.get(String(params.id));
    if (!st) return notFound("Heckle");
    st.polls += 1;
    return json(publicHeckleStatus(String(params.id), st));
  }),
  // The token is the proof; the heckle itself may predate a page reload, so it isn't required to be in memory.
  http.post(`${B}/public/heckles/:id/claim`, async ({ request }) => {
    const body = (await request.json().catch(() => ({}))) as Partial<S["PublicHeckleClaim"]>;
    if (body.signup_token !== fx.SIGNUP_TOKEN) return json(fx.errorBody("unauthorized", "That sign-up token isn't valid"), 401);
    return json(fx.REPORT);
  }),
  http.get(`${B}/r/:token`, ({ params }) => (params.token === fx.SHARE_TOKEN ? json(fx.REPORT) : notFound("Report card"))),

  // webhooks (called by Twilio, never by the app; mocked for completeness)
  http.post(`${B}/twilio/answer`, () => json({ accepted: true })),
  // CI gate (called by the GitHub Action with an API key, never by the app; mocked for completeness)
  http.post(`${B}/ci/checks`, () => json({ id: fx.fixtureId("chk", 1), status: "queued", run_id: fx.RUN_ID, details_url: "https://app.heckle.test/runs" }, 202)),
  http.get(`${B}/ci/checks/:id`, ({ params }) => json({ id: params.id, status: "passed", details_url: "https://app.heckle.test/runs" })),
  http.post(`${B}/twilio/status`, () => json({ accepted: true })),
  http.post(`${B}/twilio/recording`, () => json({ accepted: true })),
];
