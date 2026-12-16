"use client";

import { useRouter } from "next/navigation";
import { useCallback, useEffect, useSyncExternalStore } from "react";
import { signOutEverywhere } from "./actions";
import { getBackend } from "./backend";
import { AUTH_CONFIGURED, MOCK_SIGNED_OUT, SIGN_IN_PATH } from "./config";
import { MOCK_EVENT, MOCK_USER_ID, getAccessToken, getMockName, readMockCookie, setMockSignedOut } from "./session";

export interface AppUser {
  id: string;
  name: string;
  email: string;
  imageUrl?: string;
}

export interface AppAuth {
  isLoaded: boolean;
  isSignedIn: boolean;
  user: AppUser | null;
  /** The bearer token for the API (the SDK refreshes it), or null when signed out. */
  getToken: () => Promise<string | null>;
  signOut: () => Promise<void>;
}

/* ---- mock (dev bypass) ---- */

function subscribeMock(cb: () => void) {
  window.addEventListener(MOCK_EVENT, cb);
  return () => window.removeEventListener(MOCK_EVENT, cb);
}
// A string snapshot (cookie + name) keeps useSyncExternalStore's snapshot stable between renders.
const mockSnapshot = () => `${readMockCookie()}|${getMockName()}`;

function useMockAuth(): AppAuth {
  const router = useRouter();
  const snap = useSyncExternalStore(subscribeMock, mockSnapshot, () => "|");
  const [cookie, name] = [snap.slice(0, snap.indexOf("|")), snap.slice(snap.indexOf("|") + 1)];
  const signedIn = cookie !== MOCK_SIGNED_OUT;
  const signOut = useCallback(async () => {
    setMockSignedOut(true);
    router.push(SIGN_IN_PATH);
  }, [router]);
  return {
    isLoaded: true,
    isSignedIn: signedIn,
    user: signedIn ? { id: MOCK_USER_ID, name: name || "Dev User", email: "dev@heckle.local" } : null,
    getToken: getAccessToken,
    signOut,
  };
}

/* ---- Amplify Gen 3 ---- */

const PENDING = { data: null, isPending: true, isRefetching: false, error: null, likelySignedIn: null } as const;

function useAmplifyAuth(): AppAuth {
  const subscribe = useCallback((cb: () => void) => getBackend().auth.$store.subscribe(cb), []);
  const state = useSyncExternalStore(
    subscribe,
    () => getBackend().auth.$store.get(),
    () => PENDING,
  );
  useEffect(() => {
    if (getBackend().auth.$store.get().isPending) void getBackend().auth.refetch();
  }, []);
  const user = state.data?.user;
  return {
    isLoaded: !state.isPending,
    isSignedIn: !!state.data?.session,
    user: user ? { id: user.id, name: user.name || user.email || "Signed in", email: user.email ?? "", imageUrl: user.image || undefined } : null,
    getToken: getAccessToken,
    signOut: signOutEverywhere,
  };
}

/** One shape for "who is signed in", whether Amplify or the dev bypass. The mode is fixed per build. */
export const useAppAuth: () => AppAuth = AUTH_CONFIGURED ? useAmplifyAuth : useMockAuth;

