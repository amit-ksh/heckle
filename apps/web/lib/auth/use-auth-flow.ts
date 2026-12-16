"use client";

import { useRouter } from "next/navigation";
import { useCallback, useState } from "react";
import { MIN_PASSWORD_LENGTH } from "./config";
import { AuthActionError, requestPasswordReset, resetPassword, signIn, signUp } from "./actions";
import { describeAuthError } from "./errors";

export type AuthMode = "sign-in" | "sign-up" | "forgot" | "reset";

export const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;

export interface AuthValues {
  name: string;
  email: string;
  password: string;
  confirm: string;
}

export type FieldErrors = Partial<Record<keyof AuthValues, string>>;

/** Client-side checks that mirror what the backend enforces, so people get an answer without a round trip. */
export function validate(mode: AuthMode, v: AuthValues): FieldErrors {
  const errors: FieldErrors = {};
  if (mode === "sign-up" && !v.name.trim()) errors.name = "Enter your name.";
  if (mode !== "reset" && !EMAIL_RE.test(v.email.trim())) errors.email = "Enter a valid email address.";
  if (mode === "sign-in" && !v.password) errors.password = "Enter your password.";
  if ((mode === "sign-up" || mode === "reset") && v.password.length < MIN_PASSWORD_LENGTH) {
    errors.password = `Use at least ${MIN_PASSWORD_LENGTH} characters.`;
  }
  if (mode === "reset" && !errors.password && v.password !== v.confirm) errors.confirm = "The passwords don't match.";
  return errors;
}

export interface AuthFlow {
  busy: boolean;
  errors: FieldErrors;
  /** Error that isn't about one field (wrong password, unreachable backend). */
  formError: string | null;
  /** Non-error status line shown instead of the form (e.g. "Check your email"). */
  done: string | null;
  submit: (values: AuthValues) => Promise<void>;
}

/** Drives one auth form: validate, call the backend, then navigate or show the outcome. */
export function useAuthFlow(mode: AuthMode, redirectTo: string, token: string | null): AuthFlow {
  const router = useRouter();
  const [state, setState] = useState<Pick<AuthFlow, "busy" | "errors" | "formError" | "done">>({ busy: false, errors: {}, formError: null, done: null });

  const submit = useCallback(
    async (values: AuthValues) => {
      const errors = validate(mode, values);
      if (Object.keys(errors).length) {
        setState({ busy: false, errors, formError: null, done: null });
        return;
      }
      if (mode === "reset" && !token) {
        setState({ busy: false, errors: {}, formError: "This reset link is missing its token. Request a new one.", done: null });
        return;
      }
      setState({ busy: true, errors: {}, formError: null, done: null });
      try {
        const email = values.email.trim();
        if (mode === "sign-in") {
          await signIn({ email, password: values.password });
          router.push(redirectTo);
          return;
        }
        if (mode === "sign-up") {
          const outcome = await signUp({ name: values.name.trim(), email, password: values.password });
          if (outcome === "signed-in") {
            router.push(redirectTo);
            return;
          }
          setState({ busy: false, errors: {}, formError: null, done: `Account created. Check ${email} for a verification link, then sign in.` });
          return;
        }
        if (mode === "forgot") {
          await requestPasswordReset(email);
          setState({ busy: false, errors: {}, formError: null, done: `If an account uses ${email}, we've sent a link to reset the password.` });
          return;
        }
        await resetPassword({ token: token!, newPassword: values.password });
        setState({ busy: false, errors: {}, formError: null, done: "Your password is changed. You can sign in with it now." });
      } catch (e) {
        setState({ busy: false, errors: {}, formError: e instanceof AuthActionError ? e.message : describeAuthError(e), done: null });
      }
    },
    [mode, redirectTo, token, router],
  );

  return { ...state, submit };
}
