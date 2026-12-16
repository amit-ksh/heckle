"use client";

import { getBackend } from "./backend";
import { AUTH_CONFIGURED, SIGN_IN_PATH } from "./config";
import { describeAuthError } from "./errors";
import { setMockName, setMockSignedOut } from "./session";
import { setSelectedWorkspace } from "./workspace-selection";

/** Dev bypass only: signing in with this password fails, so the error path can be exercised. */
export const MOCK_BAD_PASSWORD = "wrong-password";

/** An auth failure with a message that is safe to show as is. */
export class AuthActionError extends Error {
  readonly code: string | undefined;
  constructor(message: string, code?: string) {
    super(message);
    this.name = "AuthActionError";
    this.code = code;
  }
}

/** SDK calls resolve with `{ error }` instead of throwing; turn that into a thrown, friendly error. */
function check(res: { error: { code?: string } | null }): void {
  if (res.error) throw new AuthActionError(describeAuthError(res.error), res.error.code);
}

/** Wraps a call that may throw (network) so the caller only ever sees AuthActionError. */
async function guard<T>(fn: () => Promise<T>): Promise<T> {
  try {
    return await fn();
  } catch (e) {
    if (e instanceof AuthActionError) throw e;
    throw new AuthActionError(describeAuthError(e));
  }
}

export async function signIn(input: { email: string; password: string }): Promise<void> {
  if (!AUTH_CONFIGURED) {
    if (input.password === MOCK_BAD_PASSWORD) throw new AuthActionError(describeAuthError({ code: "INVALID_EMAIL_OR_PASSWORD" }));
    setMockSignedOut(false);
    return;
  }
  await guard(async () => check(await getBackend().auth.signIn.email(input)));
}

/** Returns "signed-in", or "verify" when the backend wants the email confirmed before a session exists. */
export async function signUp(input: { name: string; email: string; password: string }): Promise<"signed-in" | "verify"> {
  if (!AUTH_CONFIGURED) {
    setMockName(input.name);
    setMockSignedOut(false);
    return "signed-in";
  }
  return guard(async () => {
    // No callbackURL: the backend refuses an untrusted one and creates no account. Verification email is off.
    const res = await getBackend().auth.signUp.email(input);
    check(res);
    return res.data.session ? "signed-in" : "verify";
  });
}

export async function requestPasswordReset(email: string): Promise<void> {
  if (!AUTH_CONFIGURED) return;
  await guard(async () => check(await getBackend().auth.requestPasswordReset({ email, redirectTo: `${window.location.origin}/reset-password` })));
}

export async function resetPassword(input: { token: string; newPassword: string }): Promise<void> {
  if (!AUTH_CONFIGURED) return;
  await guard(async () => check(await getBackend().auth.resetPassword(input)));
}

export async function updateName(name: string): Promise<void> {
  if (!AUTH_CONFIGURED) {
    setMockName(name);
    return;
  }
  await guard(async () => {
    check(await getBackend().auth.updateUser({ name }));
    await getBackend().auth.refetch();
  });
}

/** Ends the session, forgets the workspace selection and reloads on the sign-in page with a clean cache. */
export async function signOutEverywhere(): Promise<void> {
  try {
    await getBackend().auth.signOut();
  } finally {
    setSelectedWorkspace(null);
    window.location.assign(SIGN_IN_PATH);
  }
}
