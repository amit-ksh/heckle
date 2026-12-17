"use client";

import { useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { api, unwrap, type Schemas } from "./client";

type S = Schemas;

/** One turn of an imported call (the contract declares it inline). `caller` is the person who phoned the agent. */
export interface ImportTurn {
  speaker: "agent" | "caller";
  text: string;
  start_ms?: number | null;
}

/** Cache keys. Lists share a prefix with their members so invalidating a prefix refreshes both. */
export const qk = {
  health: ["health"] as const,
  readiness: ["health", "ready"] as const,
  agents: ["agents"] as const,
  agent: (id: string) => ["agents", id] as const,
  gauntlets: ["gauntlets"] as const,
  gauntlet: (id: string) => ["gauntlets", id] as const,
  hecklers: ["hecklers"] as const,
  hecklerVoices: ["hecklers", "voices"] as const,
  workspace: ["workspace", "view"] as const,
  members: ["workspace", "members"] as const,
  invites: ["workspace", "invites"] as const,
  workspaces: ["workspaces"] as const,
  invitePreview: (token: string) => ["invites", token] as const,
  usage: ["workspace", "usage"] as const,
  runs: ["runs"] as const,
  run: (id: string) => ["runs", id] as const,
  call: (id: string) => ["calls", id] as const,
  findings: ["findings"] as const,
  lockedTests: ["locked-tests"] as const,
  workspaceStats: ["workspace", "stats"] as const,
  verification: (id: string) => ["verifications", id] as const,
  report: (token: string) => ["reports", token] as const,
  apiKeys: ["workspace", "api-keys"] as const,
  alertChannels: ["workspace", "alert-channels"] as const,
  imports: (agentId: string) => ["agents", agentId, "imports"] as const,
  callImport: (id: string) => ["imports", id] as const,
};

const idParam = (id: string) => ({ params: { path: { id } } });

/* ---- queries ---- */

export const useGetHealth = () => useQuery({ queryKey: qk.health, queryFn: () => unwrap(api.GET("/health")) });
export const useGetReadiness = () => useQuery({ queryKey: qk.readiness, queryFn: () => unwrap(api.GET("/health/ready")) });

export const useListAgents = (limit?: number) =>
  useQuery({ queryKey: [...qk.agents, { limit }], queryFn: () => unwrap(api.GET("/agents", { params: { query: { limit } } })) });
export const useGetAgent = (id: string | undefined) =>
  useQuery({ queryKey: qk.agent(id ?? ""), enabled: !!id, queryFn: () => unwrap(api.GET("/agents/{id}", idParam(id!))) });

export const useListAgentVersions = (agentId: string | undefined, limit?: number) =>
  useQuery({
    queryKey: [...qk.agent(agentId ?? ""), "versions", { limit }],
    enabled: !!agentId,
    queryFn: () => unwrap(api.GET("/agents/{id}/versions", { params: { path: { id: agentId! }, query: { limit } } })),
  });

/** Gauntlets, optionally only those of one agent. */
export const useListGauntlets = (opts?: { agentId?: string | null; limit?: number }) =>
  useQuery({
    queryKey: [...qk.gauntlets, "list", { agentId: opts?.agentId ?? null, limit: opts?.limit }],
    queryFn: () => unwrap(api.GET("/gauntlets", { params: { query: { agent_id: opts?.agentId ?? undefined, limit: opts?.limit } } })),
  });

export const useListLockedTests = (opts?: { agentId?: string | null; limit?: number }) =>
  useQuery({
    queryKey: [...qk.lockedTests, "list", { agentId: opts?.agentId ?? null, limit: opts?.limit }],
    queryFn: () => unwrap(api.GET("/locked-tests", { params: { query: { agent_id: opts?.agentId ?? undefined, limit: opts?.limit } } })),
  });

export const useGetWorkspaceStats = () => useQuery({ queryKey: qk.workspaceStats, queryFn: () => unwrap(api.GET("/workspace/stats")) });

/** Polls a scenario regeneration job until it is no longer queued. */
export const useGetScenarioRegeneration = (scenarioId: string | undefined, jobId: string | undefined, intervalMs = 1000) =>
  useQuery({
    queryKey: ["scenarios", scenarioId ?? "", "regenerate", jobId ?? ""],
    enabled: !!scenarioId && !!jobId,
    staleTime: 0,
    queryFn: () => unwrap(api.GET("/scenarios/{id}/regenerate/{job_id}", { params: { path: { id: scenarioId!, job_id: jobId! } } })),
    refetchInterval: (q) => (q.state.data && q.state.data.status !== "queued" ? false : intervalMs),
  });

/** How often a gauntlet that is still being written is re-read. */
export const GAUNTLET_POLL_MS = 1000;

/**
 * Generation is asynchronous: while `generation_status` is "queued" the gauntlet is polled until it is
 * ready or failed. `fresh` always refetches on mount (a cached copy may predate generation finishing).
 */
export const useGetGauntlet = (id: string | undefined, opts?: { fresh?: boolean }) =>
  useQuery({
    queryKey: qk.gauntlet(id ?? ""),
    enabled: !!id,
    queryFn: () => unwrap(api.GET("/gauntlets/{id}", idParam(id!))),
    refetchOnMount: opts?.fresh ? "always" : true,
    refetchInterval: (q) => (q.state.data?.generation_status === "queued" ? GAUNTLET_POLL_MS : false),
  });

export const useListHecklers = (limit?: number) =>
  useQuery({ queryKey: [...qk.hecklers, { limit }], queryFn: () => unwrap(api.GET("/hecklers", { params: { query: { limit } } })) });

export const useListHecklerVoices = () =>
  useQuery({ queryKey: qk.hecklerVoices, staleTime: 5 * 60_000, queryFn: () => unwrap(api.GET("/hecklers/voices")) });

/** Name, plan, your role, member count and telephony mode of the current workspace. */
export const useGetWorkspace = () => useQuery({ queryKey: qk.workspace, queryFn: () => unwrap(api.GET("/workspace")) });
/** Plan, call credits granted, used and remaining, the reset date and spend per day. */
export const useGetWorkspaceUsage = () => useQuery({ queryKey: qk.usage, queryFn: () => unwrap(api.GET("/workspace/usage")) });
export const useListWorkspaces = () => useQuery({ queryKey: qk.workspaces, queryFn: () => unwrap(api.GET("/workspaces")) });
export const useListInvites = (enabled = true) => useQuery({ queryKey: qk.invites, enabled, queryFn: () => unwrap(api.GET("/workspace/invites")) });
/** The invite behind a link. A refusal (revoked, used, expired, wrong account) is final, so it is not retried. */
export const usePreviewInvite = (token: string, enabled = true) =>
  useQuery({ queryKey: qk.invitePreview(token), enabled, retry: false, queryFn: () => unwrap(api.GET("/invites/{token}", { params: { path: { token } } })) });
export const useListMembers =() => useQuery({ queryKey: qk.members, queryFn: () => unwrap(api.GET("/workspace/members")) });

export const useListRuns = (limit?: number) =>
  useQuery({ queryKey: [...qk.runs, "list", { limit }], queryFn: () => unwrap(api.GET("/runs", { params: { query: { limit } } })) });
export const useGetRun = (id: string | undefined) =>
  useQuery({ queryKey: qk.run(id ?? ""), enabled: !!id, queryFn: () => unwrap(api.GET("/runs/{id}", idParam(id!))) });

/** With `poll`, refetches every second until the call reaches a terminal status. */
export const useGetCall = (id: string | undefined, opts?: { poll?: boolean }) =>
  useQuery({
    queryKey: qk.call(id ?? ""),
    enabled: !!id,
    // openapi-fetch widens the fixed `audio.channels` tuple to an array; the contract guarantees the tuple.
    queryFn: () => unwrap(api.GET("/calls/{id}", idParam(id!))).then((c) => c as S["Call"]),
    refetchInterval: opts?.poll ? (q) => (q.state.data && TERMINAL_STATUSES.includes(q.state.data.status) ? false : 1000) : false,
  });

export const useListFindings = (limit?: number) =>
  useQuery({ queryKey: [...qk.findings, { limit }], queryFn: () => unwrap(api.GET("/findings", { params: { query: { limit } } })) });

const TERMINAL_STATUSES: S["CallStatus"][] = ["done", "no_answer", "couldnt_connect", "timed_out", "cancelled", "interrupted_by_infra"];

/** Polls the test call started by POST /agents/{id}/test-call until it reaches a terminal status. */
export const useGetAgentTestCall = (agentId: string | undefined, callId: string | undefined, intervalMs = 1000) =>
  useQuery({
    queryKey: ["agents", agentId ?? "", "test-call", callId ?? ""],
    enabled: !!agentId && !!callId,
    staleTime: 0,
    queryFn: () => unwrap(api.GET("/agents/{id}/test-call/{call_id}", { params: { path: { id: agentId!, call_id: callId! } } })),
    refetchInterval: (q) => (q.state.data && TERMINAL_STATUSES.includes(q.state.data.status) ? false : intervalMs),
  });

/** With `poll`, refetches until the verification has an outcome. */
export const useGetVerification = (id: string | undefined, opts?: { poll?: boolean; intervalMs?: number }) =>
  useQuery({
    queryKey: qk.verification(id ?? ""),
    enabled: !!id,
    queryFn: () => unwrap(api.GET("/verifications/{id}", idParam(id!))),
    refetchInterval: opts?.poll ? (q) => (q.state.data && q.state.data.outcome !== null ? false : (opts.intervalMs ?? 1000)) : false,
  });

export const useGetPublicReportCard = (token: string | undefined) =>
  useQuery({
    queryKey: qk.report(token ?? ""),
    enabled: !!token,
    queryFn: () => unwrap(api.GET("/r/{token}", { params: { path: { token: token! } } })),
  });

/** Polls a public heckle until it is done or failed. */
export const useGetPublicHeckle = (id: string | undefined, opts?: { intervalMs?: number }) =>
  useQuery({
    queryKey: ["public-heckle", id ?? ""] as const,
    enabled: !!id,
    queryFn: () => unwrap(api.GET("/public/heckles/{id}", idParam(id!))),
    refetchInterval: (q) => (q.state.data && (q.state.data.status === "done" || q.state.data.status === "failed") ? false : (opts?.intervalMs ?? 1500)),
  });

/** API keys for the CI gate (admin, Team plan). Pass `enabled: false` to skip the request when the plan lacks the feature. */
export const useListApiKeys = (opts?: { enabled?: boolean }) =>
  useQuery({ queryKey: qk.apiKeys, enabled: opts?.enabled ?? true, retry: false, queryFn: () => unwrap(api.GET("/workspace/api-keys")) });

/** Alert channels (admin, Team plan). Pass `enabled: false` to skip the request when the plan lacks the feature. */
export const useListAlertChannels = (opts?: { enabled?: boolean }) =>
  useQuery({ queryKey: qk.alertChannels, enabled: opts?.enabled ?? true, retry: false, queryFn: () => unwrap(api.GET("/workspace/alert-channels")) });

export const useListCallImports = (agentId: string | undefined, limit?: number) =>
  useQuery({
    queryKey: [...qk.imports(agentId ?? ""), { limit }],
    enabled: !!agentId,
    queryFn: () => unwrap(api.GET("/agents/{id}/imports", { params: { path: { id: agentId! }, query: { limit } } })),
  });

/** An imported call is judged asynchronously: with `poll` it is re-read until it reaches a terminal status. */
export const useGetCallImport = (id: string | undefined, opts?: { poll?: boolean; intervalMs?: number }) =>
  useQuery({
    queryKey: qk.callImport(id ?? ""),
    enabled: !!id,
    queryFn: () => unwrap(api.GET("/imports/{id}", idParam(id!))).then((c) => c as S["CallImport"]),
    refetchInterval: opts?.poll ? (q) => (q.state.data && TERMINAL_STATUSES.includes(q.state.data.status) ? false : (opts.intervalMs ?? 1000)) : false,
  });

/* ---- mutations ---- */

function invalidate(qc: QueryClient, ...keys: readonly (readonly unknown[])[]) {
  return Promise.all(keys.map((queryKey) => qc.invalidateQueries({ queryKey })));
}

export function useCreateAgent() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: S["AgentCreate"]) => unwrap(api.POST("/agents", { body })),
    onSuccess: () => invalidate(qc, qk.agents),
  });
}

export function useUpdateAgent(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: S["AgentUpdate"]) => unwrap(api.PATCH("/agents/{id}", { ...idParam(id), body })),
    onSuccess: (agent) => {
      qc.setQueryData(qk.agent(id), agent);
      return invalidate(qc, qk.agents);
    },
  });
}

export function useAuthoriseAgent(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: S["AuthorisationRequest"]) => unwrap(api.POST("/agents/{id}/authorise", { ...idParam(id), body })),
    onSuccess: (agent) => {
      qc.setQueryData(qk.agent(id), agent);
      return invalidate(qc, qk.agents);
    },
  });
}

export function useCreateAgentVersion(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: S["VersionCreate"]) => unwrap(api.POST("/agents/{id}/versions", { ...idParam(id), body })),
    onSuccess: () => invalidate(qc, qk.agent(id), qk.agents),
  });
}

export function useGenerateGauntlet(agentId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: S["GauntletGenerate"]) => unwrap(api.POST("/agents/{id}/gauntlets:generate", { ...idParam(agentId), body })),
    onSuccess: (g) => {
      qc.setQueryData(qk.gauntlet(g.id), g);
      return invalidate(qc, qk.gauntlets);
    },
  });
}

export function useTestAgentCall(agentId: string) {
  return useMutation({
    mutationFn: (body: S["TestCallRequest"]) => unwrap(api.POST("/agents/{id}/test-call", { ...idParam(agentId), body })),
  });
}

export function useSendAgentChatMessage(agentId: string) {
  // Nothing is cached: the conversation lives only in the chat panel's state.
  return useMutation({
    mutationFn: (body: S["ChatMessageRequest"]) => unwrap(api.POST("/agents/{id}/chat-message", { ...idParam(agentId), body })),
  });
}

export function useUpdateGauntlet(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: S["GauntletUpdate"]) => unwrap(api.PATCH("/gauntlets/{id}", { ...idParam(id), body })),
    onSuccess: (g) => {
      qc.setQueryData(qk.gauntlet(id), g);
      return invalidate(qc, qk.gauntlets);
    },
  });
}

export function useCreateScenario(gauntletId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: S["ScenarioCreate"]) => unwrap(api.POST("/gauntlets/{id}/scenarios", { ...idParam(gauntletId), body })),
    onSuccess: () => invalidate(qc, qk.gauntlet(gauntletId)),
  });
}

export function useUpdateScenario(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: S["ScenarioUpdate"]) => unwrap(api.PATCH("/scenarios/{id}", { ...idParam(id), body })),
    onSuccess: (s) => invalidate(qc, ...(s.gauntlet_id ? [qk.gauntlet(s.gauntlet_id)] : []), qk.gauntlets),
  });
}

export function useDeleteScenario() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => unwrap(api.DELETE("/scenarios/{id}", idParam(id))),
    onSuccess: () => invalidate(qc, qk.gauntlets),
  });
}

/** Starts a regeneration job; poll it with useGetScenarioRegeneration. The gauntlet refreshes once the job is ready. */
export function useRegenerateScenario(id: string) {
  return useMutation({ mutationFn: () => unwrap(api.POST("/scenarios/{id}/regenerate", idParam(id))) });
}

export function useCreateHeckler() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: S["HecklerCreate"]) => unwrap(api.POST("/hecklers", { body })),
    onSuccess: () => invalidate(qc, qk.hecklers),
  });
}

export function useUpdateHeckler(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: S["HecklerUpdate"]) => unwrap(api.PATCH("/hecklers/{id}", { ...idParam(id), body })),
    onSuccess: () => invalidate(qc, qk.hecklers),
  });
}

export function useDeleteHeckler() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => unwrap(api.DELETE("/hecklers/{id}", idParam(id))),
    onSuccess: () => invalidate(qc, qk.hecklers),
  });
}

/** A text-only exchange between a saved heckler and the fake agent. Nothing is dialled. */
export function usePreviewHeckler() {
  return useMutation({
    mutationFn: ({ id, body }: { id: string; body: S["HecklerPreviewRequest"] }) =>
      unwrap(api.POST("/hecklers/{id}/preview", { ...idParam(id), body })),
  });
}

export function useDeleteAgent() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => unwrap(api.DELETE("/agents/{id}", idParam(id))),
    onSuccess: () => invalidate(qc, qk.agents, qk.gauntlets, qk.runs),
  });
}

export function useCreateRun() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: S["RunCreate"]) => unwrap(api.POST("/runs", { body })),
    onSuccess: (r) => {
      if (r.kind === "run") qc.setQueryData(qk.run(r.id), r);
      return invalidate(qc, qk.runs, qk.usage);
    },
  });
}

export function useCancelRun(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => unwrap(api.POST("/runs/{id}/cancel", idParam(id))),
    onSuccess: (r) => {
      qc.setQueryData(qk.run(id), r);
      return invalidate(qc, qk.runs);
    },
  });
}

export function useCreateReportCard(runId: string) {
  return useMutation({
    mutationFn: (body: S["ReportCardCreate"]) => unwrap(api.POST("/runs/{id}/report-card", { ...idParam(runId), body })),
  });
}

export function useUpdateFinding(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: S["FindingUpdate"]) => unwrap(api.PATCH("/findings/{id}", { ...idParam(id), body })),
    onSuccess: () => invalidate(qc, qk.findings),
  });
}

/** Locking a finding refreshes findings (its status changes) and the locked tests. */
export function useLockFinding() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => unwrap(api.POST("/findings/{id}/lock", idParam(id))),
    onSuccess: () => invalidate(qc, qk.findings, qk.lockedTests, qk.workspaceStats),
  });
}

export function useVerifyLockedTest(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: S["VerifyRequest"]) => unwrap(api.POST("/locked-tests/{id}/verify", { ...idParam(id), body })),
    onSuccess: (v) => {
      qc.setQueryData(qk.verification(v.id), v);
      return invalidate(qc, qk.lockedTests, qk.findings, qk.runs, qk.workspaceStats);
    },
  });
}

export function useRequestPublicHeckle() {
  return useMutation({ mutationFn: (body: S["PublicHeckleRequest"]) => unwrap(api.POST("/public/heckle-me", { body })) });
}

export function useClaimPublicHeckle(id: string) {
  return useMutation({ mutationFn: (body: S["PublicHeckleClaim"]) => unwrap(api.POST("/public/heckles/{id}/claim", { ...idParam(id), body })) });
}

/* B18: API keys and alert channels */

/** The secret is in the response only once; callers must show it before it is dropped from memory. */
export function useCreateApiKey() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: S["ApiKeyCreate"]) => unwrap(api.POST("/workspace/api-keys", { body })),
    onSuccess: () => invalidate(qc, qk.apiKeys),
  });
}

export function useRevokeApiKey() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => unwrap(api.DELETE("/workspace/api-keys/{id}", idParam(id))),
    onSuccess: () => invalidate(qc, qk.apiKeys),
  });
}

export function useCreateAlertChannel() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: S["AlertChannelCreate"]) => unwrap(api.POST("/workspace/alert-channels", { body })),
    onSuccess: () => invalidate(qc, qk.alertChannels),
  });
}

export function useUpdateAlertChannel(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: S["AlertChannelUpdate"]) => unwrap(api.PATCH("/workspace/alert-channels/{id}", { ...idParam(id), body })),
    onSuccess: () => invalidate(qc, qk.alertChannels),
  });
}

export function useDeleteAlertChannel() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => unwrap(api.DELETE("/workspace/alert-channels/{id}", idParam(id))),
    onSuccess: () => invalidate(qc, qk.alertChannels),
  });
}

/** Queues a test delivery to one channel. */
export function useTestAlertChannel() {
  return useMutation({ mutationFn: (id: string) => unwrap(api.POST("/workspace/alert-channels/{id}/test", idParam(id))) });
}

/* B19: imports, workspace settings, locked test deletion */

export function useCreateCallImport(agentId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { transcript: ImportTurn[] | string }) => unwrap(api.POST("/agents/{id}/imports", { ...idParam(agentId), body })).then((c) => c as S["CallImport"]),
    onSuccess: (c) => {
      qc.setQueryData(qk.callImport(c.id), c);
      return invalidate(qc, qk.imports(agentId));
    },
  });
}

/** Drafts a scenario from an imported call into a chosen gauntlet. */
export function useCreateScenarioFromImport(importId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: S["ImportScenarioCreate"]) => unwrap(api.POST("/imports/{id}/scenario", { ...idParam(importId), body })),
    onSuccess: (s) => invalidate(qc, qk.callImport(importId), qk.gauntlets, ...(s.gauntlet_id ? [qk.gauntlet(s.gauntlet_id)] : [])),
  });
}

export function useUpdateWorkspace() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: S["WorkspaceUpdate"]) => unwrap(api.PATCH("/workspace", { body })),
    onSuccess: (w) => {
      qc.setQueryData(qk.workspace, w);
      return invalidate(qc, qk.workspace);
    },
  });
}

export function useCreateWorkspace() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: S["WorkspaceCreate"]) => unwrap(api.POST("/workspaces", { body })),
    // List it at once: useWorkspaces drops a selection the list doesn't have, so switching to the
    // new workspace before the refetch would fall back to the personal one.
    onSuccess: (ws) => {
      qc.setQueryData<S["WorkspaceSummary"][]>(qk.workspaces, (list) => (list && !list.some((w) => w.id === ws.id) ? [...list, ws] : list));
      return invalidate(qc, qk.workspaces);
    },
  });
}

export function useUpdateMember() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, role }: { id: string; role: S["Role"] }) => unwrap(api.PATCH("/workspace/members/{id}", { ...idParam(id), body: { role } })),
    onSuccess: () => invalidate(qc, qk.members, qk.workspace, qk.workspaces),
  });
}

export function useRemoveMember() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => unwrap(api.DELETE("/workspace/members/{id}", idParam(id))),
    onSuccess: () => invalidate(qc, qk.members, qk.workspace, qk.workspaces),
  });
}

export function useCreateInvite() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: S["InviteCreate"]) => unwrap(api.POST("/workspace/invites", { body })),
    onSuccess: () => invalidate(qc, qk.invites),
  });
}

export function useRevokeInvite() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => unwrap(api.DELETE("/workspace/invites/{id}", idParam(id))),
    onSuccess: () => invalidate(qc, qk.invites),
  });
}

export function useAcceptInvite() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (token: string) => unwrap(api.POST("/invites/{token}/accept", { params: { path: { token } } })),
    onSuccess: () => invalidate(qc, qk.workspaces),
  });
}

export function useDeleteLockedTest() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => unwrap(api.DELETE("/locked-tests/{id}", idParam(id))),
    onSuccess: () => invalidate(qc, qk.lockedTests, qk.findings, qk.workspaceStats),
  });
}
