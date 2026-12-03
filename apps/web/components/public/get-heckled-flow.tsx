"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Button, CallLoader, Eyebrow, Field, Frame, Icon, Receipt } from "@heckle/ui";
import { ApiError } from "@/lib/api/client";
import { useRequestPublicHeckle } from "@/lib/api/hooks";
import { toE164 } from "@/lib/phone";

/**
 * Library heckler "The Straight Shooter". The public endpoint needs a heckler id but the contract
 * has no public way to list them, so the try-it flow uses the seeded id.
 */
export const PUBLIC_HECKLER_ID = "hkl_00000000000000000000000001";

const PHASES = ["Dialling…", "Heckling…", "Judging…"] as const;

/** "90" -> "1 minute 30 seconds" */
export function retryAfterText(seconds: number): string {
  const s = Math.max(1, Math.round(seconds));
  if (s < 60) return `${s} ${s === 1 ? "second" : "seconds"}`;
  const m = Math.floor(s / 60);
  const rest = s % 60;
  return `${m} ${m === 1 ? "minute" : "minutes"}${rest ? ` ${rest} ${rest === 1 ? "second" : "seconds"}` : ""}`;
}

function retryAfterSeconds(e: ApiError): number | null {
  const d = e.details;
  const v = d.retry_after_seconds ?? d.retry_after;
  return typeof v === "number" && Number.isFinite(v) ? v : null;
}

function Notice({ children, code }: { children: React.ReactNode; code?: string }) {
  return (
    <div className="notice notice--error" role="alert" data-error-code={code}>
      <Icon name="alert" size={16} />
      <p>{children}</p>
    </div>
  );
}

interface Props {
  initialNumber?: string;
  /** How long each live phase lasts. The contract has no public status operation yet, so the phases are timed. */
  phaseMs?: number;
}

export function GetHeckledFlow({ initialNumber = "", phaseMs = 2500 }: Props) {
  const heckle = useRequestPublicHeckle();
  const [phone, setPhone] = useState(initialNumber);
  const [about, setAbout] = useState("");
  const [attested, setAttested] = useState(false);
  const [errors, setErrors] = useState<{ phone?: string; about?: string; attested?: string }>({});
  const [phase, setPhase] = useState(0);
  const started = heckle.isSuccess;
  const done = started && phase >= PHASES.length;

  useEffect(() => {
    if (!started || phase >= PHASES.length) return;
    const t = setTimeout(() => setPhase((p) => p + 1), phaseMs);
    return () => clearTimeout(t);
  }, [started, phase, phaseMs]);

  function submit(e: React.FormEvent) {
    e.preventDefault();
    const next: typeof errors = {};
    const number = toE164(phone);
    if (!number) next.phone = "Enter the number with its country code, like +1 415 555 0142.";
    if (!about.trim()) next.about = "Say in one line what your agent does.";
    if (!attested) next.attested = "Confirm you own this number or have permission to test it.";
    setErrors(next);
    if (!number || Object.keys(next).length) return;
    setPhase(0);
    heckle.mutate(
      // `about` isn't part of the contract's request yet, so it only shapes this page for now.
      { phone_number: number, heckler_id: PUBLIC_HECKLER_ID, phone_region: "US", verification_token: "unverified" },
      {
        onError: (err) => {
          if (err instanceof ApiError && (err.code === "blocked_number" || err.code === "validation_error")) setErrors({ phone: err.message });
        },
      },
    );
  }

  const err = heckle.error instanceof ApiError ? heckle.error : null;
  const retry = err ? retryAfterSeconds(err) : null;

  return (
    <main className="pub">
      <header style={{ display: "flex", flexDirection: "column", gap: "var(--space-3)" }}>
        <Eyebrow index="001">Get heckled</Eyebrow>
        <h1 className="pub__title">Get heckled in 30 seconds.</h1>
        <p className="pub__lede">One synthetic caller, one call, one receipt. Heckle only calls phone numbers you own or have permission to test.</p>
      </header>

      {!started ? (
        <Frame ticks={false}>
          <form className="pub__form" onSubmit={submit} noValidate aria-label="Get heckled">
            <Field
              label="Your agent's number"
              mono
              type="tel"
              name="number"
              autoComplete="tel"
              inputMode="tel"
              placeholder="+1 415 555 0142"
              value={phone}
              error={errors.phone}
              onChange={(e) => {
                setPhone(e.target.value);
                if (errors.phone) setErrors((p) => ({ ...p, phone: undefined }));
              }}
            />
            <Field
              label="What does the agent do?"
              hint="One line is enough, for example: books dental appointments."
              name="about"
              autoComplete="off"
              value={about}
              error={errors.about}
              onChange={(e) => {
                setAbout(e.target.value);
                if (errors.about) setErrors((p) => ({ ...p, about: undefined }));
              }}
            />
            <div>
              <label className="checkrow">
                <input
                  type="checkbox"
                  checked={attested}
                  aria-describedby={errors.attested ? "attest-err" : undefined}
                  onChange={(e) => {
                    setAttested(e.target.checked);
                    if (errors.attested) setErrors((p) => ({ ...p, attested: undefined }));
                  }}
                />
                <span>I own this number or have the owner&apos;s permission to test it, and I understand the call is recorded and transcribed.</span>
              </label>
              {errors.attested ? (
                <span className="hk-field__error" id="attest-err" role="alert" style={{ marginTop: "var(--space-2)" }}>
                  <Icon name="alert" size={14} />
                  {errors.attested}
                </span>
              ) : null}
            </div>
            {err?.code === "rate_limited" || err?.status === 429 ? (
              <Notice code="rate_limited">
                {retry != null
                  ? `That's a lot of heckling. Try again in ${retryAfterText(retry)}.`
                  : "That's a lot of heckling. Wait a little while before trying again."}
              </Notice>
            ) : err?.code === "not_authorised_number" || err?.status === 403 ? (
              <Notice code="not_authorised_number">We can&apos;t confirm you may test this number. Use a number you own, or sign up so we can verify it with you.</Notice>
            ) : err && err.code !== "blocked_number" && err.code !== "validation_error" ? (
              <Notice code={err.code}>{err.message}</Notice>
            ) : heckle.isError && !err ? (
              <Notice code="network_error">Couldn&apos;t reach Heckle. Check your connection and try again.</Notice>
            ) : null}
            <div className="hk-row" style={{ gap: "var(--space-3)", flexWrap: "wrap" }}>
              <Button type="submit" variant="primary" arrow loading={heckle.isPending}>
                Heckle my agent
              </Button>
              <Button as={Link} href="/sign-up" variant="ghost">
                Rather sign up first
              </Button>
            </div>
          </form>
        </Frame>
      ) : !done ? (
        <Frame ticks={false}>
          <div className="pub__live" data-testid="heckle-live" data-phase={PHASES[phase]}>
            <CallLoader number={toE164(phone) ?? phone} label={PHASES[phase]} size={160} />
            <ol className="pub__steps" aria-label="Progress">
              {PHASES.map((p, i) => (
                <li key={p} aria-current={i === phase ? "step" : undefined}>
                  {p.replace("…", "")}
                </li>
              ))}
            </ol>
          </div>
        </Frame>
      ) : (
        <section className="pub__form" data-testid="heckle-teaser" aria-label="Your heckle">
          <h2 className="pub__h">Your heckler has hung up.</h2>
          <p className="pub__lede">Here is what a receipt looks like. The findings from your call are in the full report.</p>
          <Receipt
            animate
            eyebrow="Receipt · example"
            outcome="contradicted"
            claim="You're booked for Tuesday at 3 PM."
            speaker="Agent"
            time="01:42"
            reason="The caller changed the time to 4 PM at 01:36. The agent confirmed the old time."
          />
          <p className="pub__sample">Example receipt, not from your call.</p>
          <div className="pub__cta">
            <p>Sign up to see the full report.</p>
            <Button as={Link} href="/sign-up" variant="primary" arrow>
              Sign up to see the full report
            </Button>
          </div>
        </section>
      )}
    </main>
  );
}
