"use client";

import { useMutation, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { api, unwrap, type Schemas } from "./client";

type S = Schemas;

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
  usage: ["workspace", "usage"] as const,
  runs: ["runs"] as const,
  run: (id: string) => ["runs", id] as const,
  call: (id: string) => ["calls", id] as const,
  findings: ["findings"] as const,
  lockedTests: ["locked-tests"] as const,
  workspaceStats: ["workspace", "stats"] as const,
  verification: (id: string) => ["verifications", id] as const,
  report: (token: string) => ["reports", token] as const,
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
