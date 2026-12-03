"use client";

import { useMemo } from "react";
import { useQueries } from "@tanstack/react-query";
import { api, unwrap } from "@/lib/api/client";
import { qk, useListAgents } from "@/lib/api/hooks";

export interface VersionOption {
  id: string;
  label: string;
  agentId: string;
  agentName: string;
  /** Newest first. */
  at: string;
}

/** Every version of every agent, from listAgentVersions. Newest first. */
export function useVersionOptions(): { options: VersionOption[]; isPending: boolean } {
  const agents = useListAgents();
  const list = useMemo(() => agents.data?.items ?? [], [agents.data]);
  // Same cache key as useListAgentVersions(agent.id), so agent pages share these results.
  const versions = useQueries({
    queries: list.map((a) => ({
      queryKey: [...qk.agent(a.id), "versions", { limit: undefined }],
      queryFn: () => unwrap(api.GET("/agents/{id}/versions", { params: { path: { id: a.id }, query: {} } })),
    })),
  });
  const options = useMemo(() => {
    const byId = new Map<string, VersionOption>();
    list.forEach((a, i) => {
      for (const v of versions[i]?.data?.items ?? []) byId.set(v.id, { id: v.id, label: v.label, agentId: a.id, agentName: a.name, at: v.created_at });
    });
    return [...byId.values()].sort((a, b) => b.at.localeCompare(a.at) || b.label.localeCompare(a.label));
  }, [list, versions]);
  return { options, isPending: agents.isPending || versions.some((v) => v.isPending) };
}

export const versionName = (o: VersionOption): string => `${o.agentName} · ${o.label}`;
