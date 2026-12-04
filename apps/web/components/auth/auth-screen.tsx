"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useState } from "react";
import { Button, Eyebrow, Field, Frame, Icon, Logo, VoiceOrb } from "@heckle/ui";
import { CLAIM_PATH, DEV_BYPASS, HOME_PATH, MOCK_CODE, SIGN_IN_PATH, SIGN_UP_PATH, safeRedirect } from "@/lib/auth/config";
import { useAppAuth } from "@/lib/auth/use-app-auth";
import { useAuthFlow, type AuthMode } from "@/lib/auth/use-auth-flow";

const COPY = {
  "sign-in": {
    eyebrow: "Sign in",
    title: "Welcome back.",
    lede: "We'll email you a 6-digit code. No password to remember.",
    other: { text: "New to Heckle?", href: SIGN_UP_PATH, label: "Create an account" },
  },
  "sign-up": {
    eyebrow: "Create account",
    title: "Get heckled.",
    lede: "Start with your email or Google. We'll send a 6-digit code to confirm it.",
    other: { text: "Already have an account?", href: SIGN_IN_PATH, label: "Sign in" },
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
  const auth = useAppAuth();
  const flow = useAuthFlow(mode, redirectTo);
  const [email, setEmail] = useState("");
  const [code, setCode] = useState("");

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

          {auth.isLoaded && auth.isSignedIn ? (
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
          ) : flow.step === "email" ? (
            <form
              className="auth__form"
              noValidate
              onSubmit={(e) => {
                e.preventDefault();
                void flow.submitEmail(email);
              }}
            >
              <p className="auth__lede">{copy.lede}</p>
              <Button type="button" variant="secondary" size="l" icon="user" loading={flow.busy} onClick={() => void flow.google()}>
                Continue with Google
              </Button>
              <div className="auth__or" aria-hidden="true">
                <span>or</span>
              </div>
              <Field
                label="Email"
                type="email"
                name="email"
                autoComplete="email"
                inputMode="email"
                placeholder="you@company.com"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                error={flow.error ?? undefined}
              />
              <Button type="submit" variant="primary" size="l" arrow loading={flow.busy}>
                Email me a code
              </Button>
              {mode === "sign-up" ? <div id="clerk-captcha" /> : null}
            </form>
          ) : (
            <form
              className="auth__form"
              noValidate
              onSubmit={(e) => {
                e.preventDefault();
                void flow.submitCode(code);
              }}
            >
              <p className="auth__lede" role="status">
                {flow.notice ?? `Enter the code we sent to ${flow.email}.`}
              </p>
              <Field
                label="6-digit code"
                name="code"
                mono
                inputMode="numeric"
                autoComplete="one-time-code"
                maxLength={6}
                placeholder="000000"
                value={code}
                onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))}
                error={flow.error ?? undefined}
                hint={DEV_BYPASS ? `Dev mode: any email works, the code is ${MOCK_CODE}.` : undefined}
              />
              <Button type="submit" variant="primary" size="l" arrow loading={flow.busy}>
                {mode === "sign-in" ? "Sign in" : "Create account"}
              </Button>
              <div className="hk-row">
                <Button type="button" variant="ghost" size="s" disabled={flow.busy} onClick={() => void flow.resend()}>
                  Resend code
                </Button>
                <Button
                  type="button"
                  variant="ghost"
                  size="s"
                  onClick={() => {
                    setCode("");
                    flow.back();
                  }}
                >
                  Use a different email
                </Button>
              </div>
            </form>
          )}

          <p className="auth__other">
            {copy.other.text}{" "}
            <Link className="auth__link" href={copy.other.href}>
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
