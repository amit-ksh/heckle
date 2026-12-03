"use client";

import { useSignIn, useSignUp } from "@clerk/nextjs";
import { useRouter } from "next/navigation";
import { useCallback, useState } from "react";
import { CLERK_KEY, MOCK_CODE, SSO_CALLBACK_PATH } from "./config";
import { setMockSignedOut } from "./use-app-auth";

export type AuthMode = "sign-in" | "sign-up";
export type AuthStep = "email" | "code";

export interface AuthFlow {
  step: AuthStep;
  email: string;
  busy: boolean;
  /** Field-level error under the current input. */
  error: string | null;
  /** Non-error status line (e.g. "Code sent again"). */
  notice: string | null;
  submitEmail: (email: string) => Promise<void>;
  submitCode: (code: string) => Promise<void>;
  resend: () => Promise<void>;
  back: () => void;
  google: () => Promise<void>;
}

export const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;
export const CODE_RE = /^\d{6}$/;

const EMAIL_ERROR = "Enter a valid email address.";
const CODE_ERROR = "Enter the 6-digit code from your email.";

/** Plain-language messages for the Clerk errors people actually hit. Matches on the stable `code`. */
export function describeError(err: unknown): string {
  const e = err as { code?: unknown; longMessage?: unknown; message?: unknown } | null;
  switch (e?.code) {
    case "form_code_incorrect":
      return "That code isn't right. Check it and try again.";
    case "verification_expired":
      return "That code has expired. Send a new one.";
    case "form_identifier_not_found":
      return "No account uses that email. Create one instead.";
    case "form_identifier_exists":
      return "An account already uses that email. Sign in instead.";
    case "too_many_requests":
      return "Too many attempts. Wait a minute and try again.";
  }
  if (typeof e?.longMessage === "string" && e.longMessage) return e.longMessage;
  return typeof e?.message === "string" && e.message ? e.message : "Something went wrong. Try again.";
}

/** Where to land after a Google round trip; read back by the SSO callback page. */
export const REDIRECT_KEY = "heckle-auth-redirect";

/** Future-API calls resolve with `{ error }` instead of throwing. */
function check(res: { error: unknown }): void {
  if (res.error) throw res.error;
}

type Core = Pick<AuthFlow, "step" | "email" | "busy" | "error" | "notice">;

/** Shared state machine. `send`, `verify` and `oauth` are the provider-specific parts. */
function useFlow(
  io: {
    send: (email: string, resend: boolean) => Promise<void>;
    verify: (code: string) => Promise<void>;
    oauth: () => Promise<void>;
  },
  onDone: () => void,
): AuthFlow {
  const [s, setS] = useState<Core>({ step: "email", email: "", busy: false, error: null, notice: null });

  const run = useCallback(async (fn: () => Promise<Partial<Core> | void>) => {
    setS((v) => ({ ...v, busy: true, error: null, notice: null }));
    try {
      const patch = await fn();
      setS((v) => ({ ...v, busy: false, ...(patch ?? {}) }));
    } catch (e) {
      setS((v) => ({ ...v, busy: false, error: describeError(e) }));
    }
  }, []);

  return {
    ...s,
    submitEmail: async (raw) => {
      const email = raw.trim();
      if (!EMAIL_RE.test(email)) {
        setS((v) => ({ ...v, error: EMAIL_ERROR, notice: null }));
        return;
      }
      await run(async () => {
        await io.send(email, false);
        return { step: "code", email, notice: `We sent a 6-digit code to ${email}.` };
      });
    },
    submitCode: async (raw) => {
      const code = raw.replace(/\s/g, "");
      if (!CODE_RE.test(code)) {
        setS((v) => ({ ...v, error: CODE_ERROR, notice: null }));
        return;
      }
      await run(async () => {
        await io.verify(code);
        onDone();
      });
    },
    resend: () =>
      run(async () => {
        await io.send(s.email, true);
        return { notice: `Code sent again to ${s.email}.` };
      }),
    back: () => setS({ step: "email", email: s.email, busy: false, error: null, notice: null }),
    google: () => run(() => io.oauth()),
  };
}

/* ---- mock provider (dev bypass) ---- */

function useMockFlow(redirectTo: string): AuthFlow {
  const router = useRouter();
  return useFlow(
    {
      send: async () => {},
      verify: async (code) => {
        if (code !== MOCK_CODE) throw new Error("That code isn't right. Check it and try again.");
        setMockSignedOut(false);
      },
      oauth: async () => {
        setMockSignedOut(false);
        router.push(redirectTo);
      },
    },
    () => router.push(redirectTo),
  );
}

/* ---- Clerk providers: email verification code and Google only, never a password ---- */

type Navigate = (p: { decorateUrl: (u: string) => string }) => void;

function useNavigate(redirectTo: string): Navigate {
  const router = useRouter();
  return ({ decorateUrl }) => {
    const url = decorateUrl(redirectTo);
    if (url.startsWith("http")) window.location.href = url;
    else router.push(url);
  };
}

function rememberRedirect(redirectTo: string) {
  try {
    sessionStorage.setItem(REDIRECT_KEY, redirectTo);
  } catch {
    /* storage unavailable: the callback falls back to the home page */
  }
}

function useClerkSignInFlow(redirectTo: string): AuthFlow {
  const { signIn } = useSignIn();
  const navigate = useNavigate(redirectTo);
  return useFlow(
    {
      send: async (email, resend) => {
        if (!resend) check(await signIn.create({ identifier: email }));
        check(await signIn.emailCode.sendCode());
      },
      verify: async (code) => {
        check(await signIn.emailCode.verifyCode({ code }));
        if (signIn.status !== "complete") throw new Error("Sign-in needs another step this app doesn't support yet.");
        check(await signIn.finalize({ navigate }));
      },
      oauth: async () => {
        rememberRedirect(redirectTo);
        check(await signIn.sso({ strategy: "oauth_google", redirectUrl: redirectTo, redirectCallbackUrl: SSO_CALLBACK_PATH }));
      },
    },
    () => {},
  );
}

function useClerkSignUpFlow(redirectTo: string): AuthFlow {
  const { signUp } = useSignUp();
  const navigate = useNavigate(redirectTo);
  return useFlow(
    {
      send: async (email, resend) => {
        if (!resend) check(await signUp.create({ emailAddress: email }));
        check(await signUp.verifications.sendEmailCode());
      },
      verify: async (code) => {
        check(await signUp.verifications.verifyEmailCode({ code }));
        if (signUp.status !== "complete") throw new Error("Sign-up needs another step this app doesn't support yet.");
        check(await signUp.finalize({ navigate }));
      },
      oauth: async () => {
        rememberRedirect(redirectTo);
        check(await signUp.sso({ strategy: "oauth_google", redirectUrl: redirectTo, redirectCallbackUrl: SSO_CALLBACK_PATH }));
      },
    },
    () => {},
  );
}

/** The mode is fixed per build, so choosing the hook here keeps hook order stable. */
export function useAuthFlow(mode: AuthMode, redirectTo: string): AuthFlow {
  const hook = !CLERK_KEY ? useMockFlow : mode === "sign-in" ? useClerkSignInFlow : useClerkSignUpFlow;
  return hook(redirectTo);
}
