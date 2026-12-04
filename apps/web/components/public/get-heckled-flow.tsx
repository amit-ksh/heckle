"use client";

import Link from "next/link";
import { useRef, useState } from "react";
import { Button, CallLoader, Eyebrow, Field, Frame, Icon, Receipt } from "@heckle/ui";
import { ApiError, type Schemas } from "@/lib/api/client";
import { clock, speakerLabel } from "@/components/runs/format";
import { useGetPublicHeckle, useRequestPublicHeckle } from "@/lib/api/hooks";
import { toE164 } from "@/lib/phone";

const PHASES = ["Dialling…", "Heckling…", "Judging…"] as const;
const PHASE_OF: Record<string, number> = { queued: 0, dialling: 0, heckling: 1, judging: 2 };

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
  const v = d.retry_after_seconds;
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
  /** How often the heckle's status is polled. */
  pollMs?: number;
}

export function GetHeckledFlow({ initialNumber = "", pollMs = 1500 }: Props) {
  const heckle = useRequestPublicHeckle();
  const [phone, setPhone] = useState(initialNumber);
  const [about, setAbout] = useState("");
  const [attested, setAttested] = useState(false);
  const [errors, setErrors] = useState<{ phone?: string; about?: string; attested?: string }>({});
  /** The last request sent, so "Try again" re-submits the same number rather than asking for it again. */
  const lastRequest = useRef<Schemas["PublicHeckleRequest"] | null>(null);
  const [retrying, setRetrying] = useState(false);
  const started = heckle.isSuccess || (retrying && heckle.isPending);
  const status = useGetPublicHeckle(heckle.data?.id, { intervalMs: pollMs });
  const state = status.data?.status ?? heckle.data?.status ?? "queued";
  const phase = PHASE_OF[state] ?? 0;
  const done = started && state === "done";
  const failed = started && state === "failed";

  function submit(e: React.FormEvent) {
    e.preventDefault();
    const next: typeof errors = {};
    const number = toE164(phone);
    if (!number) next.phone = "Enter the number with its country code, like +1 415 555 0142.";
    if (!about.trim()) next.about = "Say in one line what your agent does.";
    if (!attested) next.attested = "Confirm you own this number or have permission to test it.";
    setErrors(next);
    if (!number || Object.keys(next).length) return;
    const request = { phone_number: number, phone_region: "US", agent_description: about.trim() };
    lastRequest.current = request;
    heckle.mutate(
      request,
      {
        onError: (err) => {
          if (err instanceof ApiError && (err.code === "blocked_number" || err.code === "validation_error")) setErrors({ phone: err.message });
        },
      },
    );
  }

  function tryAgain() {
    const request = lastRequest.current;
    if (!request) {
      heckle.reset();
      return;
    }
    setRetrying(true);
    heckle.mutate(request, { onSettled: () => setRetrying(false) });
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
      ) : failed ? (
        <Frame ticks={false}>
          <div className="pub__empty" data-testid="heckle-unreachable" role="status">
            <Icon name="phone" size={28} strokeWidth={1.5} />
            <Eyebrow>Not connected</Eyebrow>
            <h2 className="pub__h">We couldn&apos;t reach that number.</h2>
            <p className="pub__lede">
              The call never connected, so nothing was judged. That says nothing about your agent. Check the number, make sure the line is up, and try again.
            </p>
            <Button type="button" variant="primary" onClick={tryAgain}>
              Try again
            </Button>
          </div>
        </Frame>
      ) : !done ? (
        <Frame ticks={false}>
          <div className="pub__live" data-testid="heckle-live" data-phase={PHASES[phase]}>
            <CallLoader number={toE164(phone) ?? phone} label={PHASES[phase]} size={160} />
            {status.isError ? <Notice code="network_error">Couldn&apos;t check on your heckle. Retrying…</Notice> : null}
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
        <Teaser teaser={status.data?.teaser ?? null} signupToken={status.data?.signup_token ?? null} heckleId={heckle.data?.id ?? null} />
      )}
    </main>
  );
}

function Teaser({ teaser, signupToken, heckleId }: { teaser: Schemas["Receipt"] | null; signupToken: string | null; heckleId: string | null }) {
  const moment = teaser?.evidence[teaser.evidence.length - 1];
  // The claim needs both: the token proves it, the id says which heckle to claim.
  const href = signupToken ? `/sign-up?claim=${encodeURIComponent(signupToken)}${heckleId ? `&heckle=${encodeURIComponent(heckleId)}` : ""}` : "/sign-up";
  return (
    <section className="pub__form" data-testid="heckle-teaser" aria-label="Your heckle">
      <h2 className="pub__h">Your heckler has hung up.</h2>
      {teaser && moment ? (
        <>
          <p className="pub__lede">Here is a receipt from your call. The rest of the findings are in the full report.</p>
          <Receipt
            animate
            eyebrow="Receipt · your call"
            index={teaser.number != null ? String(teaser.number).padStart(3, "0") : undefined}
            outcome="contradicted"
            claim={moment.quote}
            speaker={speakerLabel(moment.speaker)}
            time={clock(moment.offset_ms)}
            reason="The transcript contradicts this claim."
            evidence={teaser.evidence.map((e) => ({ time: clock(e.offset_ms), who: speakerLabel(e.speaker), text: e.quote }))}
          />
        </>
      ) : (
        <p className="pub__lede">Your call finished without a contradicted claim. The full report has every claim we checked.</p>
      )}
      <div className="pub__cta">
        <p>Sign up to see the full report.</p>
        <Button as={Link} href={href} variant="primary" arrow>
          Sign up to see the full report
        </Button>
      </div>
    </section>
  );
}
