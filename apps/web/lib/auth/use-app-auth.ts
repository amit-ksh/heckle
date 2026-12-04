"use client";

import { useClerk, useUser } from "@clerk/nextjs";
import { useRouter } from "next/navigation";
import { useCallback, useSyncExternalStore } from "react";
import { clerkAppearance } from "@/components/auth/appearance";
import { CLERK_KEY, MOCK_COOKIE, MOCK_SIGNED_OUT, SIGN_IN_PATH } from "./config";

export interface AppUser {
  name: string;
  email: string;
  imageUrl?: string;
}

export interface AppAuth {
  isLoaded: boolean;
  isSignedIn: boolean;
  user: AppUser | null;
  signOut: () => Promise<void>;
  /** Opens the Clerk account page; the dev bypass has no account to manage, so it goes to Settings. */
  manageAccount: () => void;
}

const MOCK_USER: AppUser = { name: "Dev User", email: "dev@heckle.local" };
const EVENT = "heckle-mock-auth";

/* ---- mock (dev bypass) ---- */

function readMockCookie(): string {
  return document.cookie.split("; ").find((c) => c.startsWith(`${MOCK_COOKIE}=`))?.split("=")[1] ?? "";
}

export function setMockSignedOut(signedOut: boolean): void {
  document.cookie = signedOut ? `${MOCK_COOKIE}=${MOCK_SIGNED_OUT}; path=/; SameSite=Lax` : `${MOCK_COOKIE}=; path=/; max-age=0; SameSite=Lax`;
  window.dispatchEvent(new Event(EVENT));
}

function subscribeMock(cb: () => void) {
  window.addEventListener(EVENT, cb);
  return () => window.removeEventListener(EVENT, cb);
}

function useMockAuth(): AppAuth {
  const router = useRouter();
  const cookie = useSyncExternalStore(subscribeMock, readMockCookie, () => "");
  const signedIn = cookie !== MOCK_SIGNED_OUT;
  const signOut = useCallback(async () => {
    setMockSignedOut(true);
    router.push(SIGN_IN_PATH);
  }, [router]);
  const manageAccount = useCallback(() => router.push("/settings"), [router]);
  return { isLoaded: true, isSignedIn: signedIn, user: signedIn ? MOCK_USER : null, signOut, manageAccount };
}

/* ---- clerk ---- */

function useClerkAuth(): AppAuth {
  const { isLoaded, isSignedIn, user } = useUser();
  const clerk = useClerk();
  const signOut = useCallback(() => clerk.signOut({ redirectUrl: SIGN_IN_PATH }), [clerk]);
  return {
    isLoaded,
    isSignedIn: !!isSignedIn,
    user: user
      ? { name: user.fullName || user.primaryEmailAddress?.emailAddress || "Signed in", email: user.primaryEmailAddress?.emailAddress ?? "", imageUrl: user.imageUrl }
      : null,
    signOut,
    manageAccount: () => clerk.openUserProfile({ appearance: clerkAppearance }),
  };
}

/** One shape for "who is signed in", whether Clerk or the dev bypass. The mode is fixed per build. */
export const useAppAuth: () => AppAuth = CLERK_KEY ? useClerkAuth : useMockAuth;
