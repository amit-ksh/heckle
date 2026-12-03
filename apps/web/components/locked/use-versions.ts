"use client";

import { useMemo } from "react";
import { useListAgents, useListRuns } from "@/lib/api/hooks";

export interface VersionOption {
  id: string;
  label: string;
  agentName: string;
  /** Newest first. */
  at: string;
}

/**
 * Every agent version the app can name. The contract has no "list versions" operation, so versions
 * come from each agent's latest version and from the runs that used them.
 */
export function useVersionOptions(): { options: VersionOption[]; isPending: boolean } {
  const agents = useListAgents();
  const runs = useListRuns();
  const options = useMemo(() => {
    const byId = new Map<string, VersionOption>();
    for (const a of agents.data?.items ?? []) {
      const v = a.latest_version;
      if (v) byId.set(v.id, { id: v.id, label: v.label, agentName: a.name, at: v.created_at });
    }
    for (const r of runs.data?.items ?? []) {
      if (!byId.has(r.agent_version_id)) {
        byId.set(r.agent_version_id, { id: r.agent_version_id, label: r.agent_version_label, agentName: r.agent_name, at: r.created_at });
      }
    }
    return [...byId.values()].sort((a, b) => b.at.localeCompare(a.at) || b.label.localeCompare(a.label));
  }, [agents.data, runs.data]);
  return { options, isPending: agents.isPending || runs.isPending };
}

export const versionName = (o: VersionOption): string => `${o.agentName} · ${o.label}`;
