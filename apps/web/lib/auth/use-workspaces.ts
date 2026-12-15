"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useSyncExternalStore } from "react";
import type { Schemas } from "@/lib/api/client";
import { useCreateWorkspace, useListWorkspaces } from "@/lib/api/hooks";
import { getSelectedWorkspace, resolveWorkspace, setSelectedWorkspace, subscribeSelectedWorkspace } from "./workspace-selection";

export type WorkspaceOption = Schemas["WorkspaceSummary"];

export interface Workspaces {
  isLoaded: boolean;
  /** The workspace requests are sent for; undefined until the list loads. */
  current: WorkspaceOption | undefined;
  /** Personal first, as the API lists them. */
  options: WorkspaceOption[];
  /** True when the current workspace is a shared one (members can be invited). */
  isShared: boolean;
  switchTo: (id: string) => Promise<void>;
  create: (name: string) => Promise<WorkspaceOption>;
}

/**
 * The workspaces you belong to and the one you are in. The selection lives in localStorage
 * (`heckle.workspace`), defaults to the personal workspace and is cleared when the API no longer lists it.
 * Changing it refetches everything, since every query is scoped to the workspace.
 */
export function useWorkspaces(): Workspaces {
  const qc = useQueryClient();
  const list = useListWorkspaces();
  const selected = useSyncExternalStore(subscribeSelectedWorkspace, getSelectedWorkspace, () => null);
  const createWorkspace = useCreateWorkspace();
  const options = list.data ?? [];
  const { current, stale } = resolveWorkspace(options, selected);

  useEffect(() => {
    if (list.isSuccess && stale) {
      setSelectedWorkspace(null);
      void qc.invalidateQueries();
    }
  }, [list.isSuccess, stale, qc]);

  const switchTo = useCallback(
    async (id: string) => {
      setSelectedWorkspace(id);
      await qc.invalidateQueries();
    },
    [qc],
  );

  const create = useCallback(
    async (name: string) => {
      const ws = await createWorkspace.mutateAsync({ name });
      await switchTo(ws.id);
      return ws;
    },
    [createWorkspace, switchTo],
  );

  return { isLoaded: list.isSuccess, current, options, isShared: !!current && !current.personal, switchTo, create };
}
