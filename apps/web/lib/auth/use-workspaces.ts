"use client";

import { useClerk, useOrganization, useOrganizationList } from "@clerk/nextjs";
import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useSyncExternalStore } from "react";
import { clerkAppearance } from "@/components/auth/appearance";
import { CLERK_KEY } from "./config";

export interface WorkspaceOption {
  id: string;
  name: string;
  /** Personal workspaces are not Clerk organisations. */
  personal: boolean;
}

export interface Workspaces {
  current: WorkspaceOption;
  options: WorkspaceOption[];
  /** True when the current workspace is a Clerk organisation (members can be invited). */
  isOrganisation: boolean;
  switchTo: (id: string) => Promise<void>;
  createOrganisation: () => void;
  /** Opens Clerk's organisation profile (invites, roles). Mock mode opens our stand-in instead. */
  openOrganisationProfile: () => void;
}

export const PERSONAL: WorkspaceOption = { id: "personal", name: "Personal workspace", personal: true };

/* ---- mock (dev bypass): a tiny in-memory store so the switcher is usable without Clerk ---- */

interface MockState {
  options: WorkspaceOption[];
  currentId: string;
  profileOpen: boolean;
}
let mock: MockState = { options: [PERSONAL, { id: "org_acme", name: "Acme Voice", personal: false }], currentId: "personal", profileOpen: false };
const listeners = new Set<() => void>();
const setMock = (next: Partial<MockState>) => {
  mock = { ...mock, ...next };
  listeners.forEach((l) => l());
};
const subscribeMock = (cb: () => void) => {
  listeners.add(cb);
  return () => listeners.delete(cb);
};
export const resetMockWorkspaces = () => setMock({ options: [PERSONAL, { id: "org_acme", name: "Acme Voice", personal: false }], currentId: "personal", profileOpen: false });

/** The mock "Invite and manage" dialog is controlled from here so the settings page can open it. */
export function useMockProfileOpen(): [boolean, (open: boolean) => void] {
  const open = useSyncExternalStore(subscribeMock, () => mock.profileOpen, () => false);
  return [open, (v) => setMock({ profileOpen: v })];
}

function useMockWorkspaces(): Workspaces {
  const qc = useQueryClient();
  const state = useSyncExternalStore(subscribeMock, () => mock, () => mock);
  const current = state.options.find((o) => o.id === state.currentId) ?? PERSONAL;
  const switchTo = useCallback(
    async (id: string) => {
      setMock({ currentId: id });
      await qc.invalidateQueries();
    },
    [qc],
  );
  const createOrganisation = useCallback(() => {
    const n = mock.options.filter((o) => !o.personal).length + 1;
    const created = { id: `org_new_${n}`, name: `New organisation ${n}`, personal: false };
    setMock({ options: [...mock.options, created], currentId: created.id });
    void qc.invalidateQueries();
  }, [qc]);
  return {
    current,
    options: state.options,
    isOrganisation: !current.personal,
    switchTo,
    createOrganisation,
    openOrganisationProfile: () => setMock({ profileOpen: true }),
  };
}

/* ---- clerk ---- */

function useClerkWorkspaces(): Workspaces {
  const clerk = useClerk();
  const qc = useQueryClient();
  const { organization } = useOrganization();
  const { setActive, userMemberships } = useOrganizationList({ userMemberships: { infinite: true } });
  const orgs: WorkspaceOption[] = (userMemberships?.data ?? []).map((m) => ({ id: m.organization.id, name: m.organization.name, personal: false }));
  const options = [PERSONAL, ...orgs];
  const current = organization ? { id: organization.id, name: organization.name, personal: false } : PERSONAL;
  return {
    current,
    options: options.some((o) => o.id === current.id) ? options : [...options, current],
    isOrganisation: !!organization,
    switchTo: async (id) => {
      await setActive?.({ organization: id === PERSONAL.id ? null : id });
      await qc.invalidateQueries();
    },
    createOrganisation: () => clerk.openCreateOrganization({ appearance: clerkAppearance }),
    openOrganisationProfile: () => clerk.openOrganizationProfile({ appearance: clerkAppearance }),
  };
}

/** The workspaces you belong to and the one you are in. The mode is fixed per build, like useAppAuth. */
export const useWorkspaces: () => Workspaces = CLERK_KEY ? useClerkWorkspaces : useMockWorkspaces;
