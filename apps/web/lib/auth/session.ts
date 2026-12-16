"use client";

import { MOCK_COOKIE, MOCK_SIGNED_OUT, AUTH_CONFIGURED } from "./config";
import { getBackend } from "./backend";

/* ---- mock (dev bypass) user, shared by the hook and the actions ---- */

export const MOCK_EVENT = "heckle-mock-auth";
export const MOCK_USER_ID = "user_dev";
let mockName = "Dev User";
export const getMockName = () => mockName;
export function setMockName(name: string): void {
  mockName = name;
  window.dispatchEvent(new Event(MOCK_EVENT));
}
export function readMockCookie(): string {
  return document.cookie.split("; ").find((c) => c.startsWith(`${MOCK_COOKIE}=`))?.split("=")[1] ?? "";
}
export function setMockSignedOut(signedOut: boolean): void {
  document.cookie = signedOut ? `${MOCK_COOKIE}=${MOCK_SIGNED_OUT}; path=/; SameSite=Lax` : `${MOCK_COOKIE}=; path=/; max-age=0; SameSite=Lax`;
  window.dispatchEvent(new Event(MOCK_EVENT));
}

/** The 15-minute JWT for the API, or null when signed out. The SDK refreshes it as needed. */
export async function getAccessToken(): Promise<string | null> {
  if (!AUTH_CONFIGURED) return null;
  try {
    const { data } = await getBackend().auth.getSession();
    return data.session?.access_token ?? null;
  } catch {
    return null;
  }
}
