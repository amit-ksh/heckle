"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useState } from "react";
import { Button, Eyebrow, Field, Frame, Icon, Logo, VoiceOrb } from "@heckle/ui";
import { CLAIM_PATH, FORGOT_PATH, HOME_PATH, MIN_PASSWORD_LENGTH, SIGN_IN_PATH, SIGN_UP_PATH, safeRedirect } from "@/lib/auth/config";
import { useAppAuth } from "@/lib/auth/use-app-auth";
import { useAuthFlow, type AuthMode } from "@/lib/auth/use-auth-flow";

const COPY = {
  "sign-in": {
    eyebrow: "Sign in",
    title: "Welcome back.",
    lede: "Sign in with your email and password.",
    submit: "Sign in",
    other: { text: "New to Heckle?", href: SIGN_UP_PATH, label: "Create an account" },
  },
  "sign-up": {
    eyebrow: "Create account",
    title: "Get heckled.",
    lede: `Create an account with your email. Passwords need at least ${MIN_PASSWORD_LENGTH} characters.`,
    submit: "Create account",
    other: { text: "Already have an account?", href: SIGN_IN_PATH, label: "Sign in" },
  },
  forgot: {
    eyebrow: "Reset password",
    title: "Forgot your password?",
    lede: "Enter your email and we'll send a link to choose a new one.",
    submit: "Send reset link",
    other: { text: "Remembered it?", href: SIGN_IN_PATH, label: "Back to sign in" },
  },
  reset: {
    eyebrow: "Reset password",
    title: "Choose a new password.",
    lede: `Use at least ${MIN_PASSWORD_LENGTH} characters.`,
    submit: "Change password",
    other: { text: "Need a new link?", href: FORGOT_PATH, label: "Send another" },
  },
} as const;

/** Split layout: night stage on the left, the form on paper on the right. */
export function AuthScreen({ mode }: { mode: AuthMode }) {
  const copy = COPY[mode];
  const params = useSearchParams();
  // A visitor coming from a public heckle carries its sign-up token; after sign-up the claim page redeems it.
  const claim = params.get("claim");
  const heckle = params.get("heckle");
  const redirectTo =
    mode === "sign-up" && claim && heckle
      ? `${CLAIM_PATH}?claim=${encodeURIComponent(claim)}&heckle=${encodeURIComponent(heckle)}`
      : safeRedirect(params.get("redirect_url"));
  // Carry the destination across the sign-in / sign-up switch.
  const carry = (href: string) => {
    const q = new URLSearchParams();
    if (params.get("redirect_url")) q.set("redirect_url", params.get("redirect_url")!);
    if (claim && heckle) {
      q.set("claim", claim);
      q.set("heckle", heckle);
    }
    return q.size ? `${href}?${q}` : href;
  };
  const auth = useAppAuth();
  const flow = useAuthFlow(mode, redirectTo, params.get("token"));
  const [values, setValues] = useState({ name: "", email: "", password: "", confirm: "" });
  const set = (key: keyof typeof values) => (e: React.ChangeEvent<HTMLInputElement>) => setValues((v) => ({ ...v, [key]: e.target.value }));
  const showSigned = auth.isLoaded && auth.isSignedIn && (mode === "sign-in" || mode === "sign-up");

  return (
    <div className="auth">
      <aside className="auth__stage" aria-hidden="false">
        <Frame tone="night" stipple stipplePosition="top" ticks={false} bare={false} className="auth__frame">
          <Logo size={26} tone="night" />
          <div className="auth__orb" aria-hidden="true">
            <VoiceOrb size={280} state="speaking" tone="night" />
          </div>
          <div className="auth__pitch">
            <Eyebrow index="001">Voice agent QA</Eyebrow>
            <p className="auth__tag">
              Get heckled <span className="hk-serif">before</span> your customers do.
            </p>
          </div>
        </Frame>
      </aside>

      <main className="auth__panel">
        <div className="auth__card">
          <div className="auth__logo-mobile">
            <Logo size={24} />
          </div>
          <Eyebrow index="002">{copy.eyebrow}</Eyebrow>
          <h1 className="auth__title">{copy.title}</h1>

          {showSigned ? (
            <div className="auth__signed" role="status">
              <p className="auth__lede">You&apos;re already signed in{auth.user?.email ? ` as ${auth.user.email}` : ""}.</p>
              <div className="hk-row">
                <Button as={Link} href={redirectTo === HOME_PATH ? HOME_PATH : redirectTo} variant="primary" size="l" arrow>
                  Continue to Heckle
                </Button>
                <Button variant="ghost" size="l" onClick={() => void auth.signOut()}>
                  Use another account
                </Button>
              </div>
            </div>
          ) : flow.done ? (
            <div className="auth__signed" role="status">
              <p className="auth__lede">{flow.done}</p>
              {mode === "reset" ? (
                <Button as={Link} href={SIGN_IN_PATH} variant="primary" size="l" arrow>
                  Sign in
                </Button>
              ) : null}
            </div>
          ) : (
            <form
              className="auth__form"
              noValidate
              onSubmit={(e) => {
                e.preventDefault();
                void flow.submit(values);
              }}
            >
              <p className="auth__lede">{copy.lede}</p>
              {flow.formError ? (
                <p className="auth__error" role="alert">
                  <Icon name="alert" size={16} />
                  {flow.formError}
                </p>
              ) : null}
              {mode === "sign-up" ? (
                <Field label="Name" name="name" autoComplete="name" placeholder="Ada Lovelace" value={values.name} onChange={set("name")} error={flow.errors.name} />
              ) : null}
              {mode !== "reset" ? (
                <Field
                  label="Email"
                  type="email"
                  name="email"
                  autoComplete="email"
                  inputMode="email"
                  placeholder="you@company.com"
                  value={values.email}
                  onChange={set("email")}
                  error={flow.errors.email}
                />
              ) : null}
              {mode !== "forgot" ? (
                <Field
                  label={mode === "reset" ? "New password" : "Password"}
                  type="password"
                  name="password"
                  autoComplete={mode === "sign-in" ? "current-password" : "new-password"}
                  value={values.password}
                  onChange={set("password")}
                  error={flow.errors.password}
                />
              ) : null}
              {mode === "reset" ? (
                <Field label="Confirm new password" type="password" name="confirm" autoComplete="new-password" value={values.confirm} onChange={set("confirm")} error={flow.errors.confirm} />
              ) : null}
              <Button type="submit" variant="primary" size="l" arrow loading={flow.busy}>
                {copy.submit}
              </Button>
              {mode === "sign-in" ? (
                <p className="auth__other">
                  <Link className="auth__link" href={FORGOT_PATH}>
                    Forgot your password?
                  </Link>
                </p>
              ) : null}
            </form>
          )}

          <p className="auth__other">
            {copy.other.text}{" "}
            <Link className="auth__link" href={mode === "sign-in" || mode === "sign-up" ? carry(copy.other.href) : copy.other.href}>
              {copy.other.label}
            </Link>
          </p>
          <p className="auth__fine">
            <Icon name="lock" size={14} /> Heckle only calls numbers you own or have permission to test.
          </p>
        </div>
      </main>
    </div>
  );
}
