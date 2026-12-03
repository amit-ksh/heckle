"use client";

import Link from "next/link";
import { Button, Eyebrow, Frame, Icon, Receipt, Severity, Skeleton, StatTile } from "@heckle/ui";
import { clock, speakerLabel } from "@/components/runs/format";
import { ApiError } from "@/lib/api/client";
import { useGetPublicReportCard } from "@/lib/api/hooks";

const SEVERITIES = ["critical", "high", "medium", "low"] as const;

const date = (iso: string) => new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });

function Cta({ children = "Heckle your own agent" }: { children?: string }) {
  return (
    <Button as={Link} href="/get-heckled" variant="primary" arrow>
      {children}
    </Button>
  );
}

/** The public report card behind a share link. No app shell, no auth. */
export function PublicReport({ token }: { token: string }) {
  const q = useGetPublicReportCard(token);

  if (q.isPending) {
    return (
      <main className="pub" aria-busy="true">
        <div role="status" aria-label="Loading report card" style={{ display: "flex", flexDirection: "column", gap: "var(--space-4)" }}>
          <Skeleton height={48} width="60%" />
          <Skeleton height={96} />
          <Skeleton height={180} />
        </div>
      </main>
    );
  }

  if (q.isError) {
    const gone = q.error instanceof ApiError && (q.error.status === 404 || q.error.status === 410);
    return (
      <main className="pub">
        <Frame ticks={false}>
          <div className="pub__empty" data-testid={gone ? "report-not-found" : "report-error"} role="alert">
            <Icon name="alert" size={28} strokeWidth={1.5} />
            <Eyebrow>{gone ? "Report card" : "Something went wrong"}</Eyebrow>
            <h1 className="pub__title">{gone ? "This report card isn't available." : "Couldn't load this report card."}</h1>
            <p className="pub__lede">
              {gone
                ? "The link may have expired, or its owner turned sharing off. Check the link you were sent, or run your own heckle."
                : "Check your connection and try again."}
            </p>
            <div className="hk-row" style={{ gap: "var(--space-3)", flexWrap: "wrap" }}>
              {gone ? null : (
                <Button variant="secondary" onClick={() => void q.refetch()}>
                  Try again
                </Button>
              )}
              <Cta />
            </div>
          </div>
        </Frame>
      </main>
    );
  }

  const r = q.data;
  const top = r.receipts[0];
  const moment = top?.evidence[top.evidence.length - 1];
  const severities = SEVERITIES.filter((s) => (r.findings_by_severity[s] ?? 0) > 0);

  return (
    <main className="pub">
      <header className="stack" style={{ display: "flex", flexDirection: "column", gap: "var(--space-3)" }}>
        <Eyebrow>Report card</Eyebrow>
        <h1 className="pub__title">{r.agent_name}</h1>
        <div className="pub__meta">
          <span className="hk-mono">{`Agent ${r.agent_version_label}`}</span>
          <span className="hk-mono">{date(r.created_at)}</span>
          {r.gauntlet_name ? <span className="hk-mono">{`Gauntlet: ${r.gauntlet_name}`}</span> : null}
        </div>
        {r.hecklers_used.length ? (
          <p className="pub__lede" data-testid="hecklers-used">
            {`Hecklers used: ${r.hecklers_used.map((h) => h.name).join(", ")}`}
          </p>
        ) : null}
        <p className="pub__lede">Heckle called this agent with callers built to break it, then checked every claim against what was actually said.</p>
      </header>

      <section className="pub__stats" aria-label="Results">
        <StatTile label="Pass rate" value={r.pass_rate == null ? "—" : Math.round(r.pass_rate * 100)} unit={r.pass_rate == null ? undefined : "%"} />
        <StatTile label="Contradicted claims" value={r.claims.contradicted} />
        <StatTile label="Consistent claims" value={r.claims.consistent} />
        <StatTile label="Fixes verified" value={r.fixes_verified} tone={r.fixes_verified > 0 ? "lime" : "paper"} />
      </section>

      {severities.length ? (
        <ul className="pub__sev" aria-label="Findings by severity">
          {severities.map((s) => (
            <li key={s}>
              <Severity level={s} />
              <span className="hk-mono">{`× ${r.findings_by_severity[s]}`}</span>
            </li>
          ))}
        </ul>
      ) : null}

      {top && moment ? (
        <section className="stack" style={{ display: "flex", flexDirection: "column", gap: "var(--space-3)" }} aria-label="Top receipt">
          <h2 className="pub__h">The receipt</h2>
          <div data-testid="public-receipt">
            <Receipt
              animate
              index={top.number != null ? String(top.number).padStart(3, "0") : undefined}
              outcome="contradicted"
              claim={moment.quote}
              speaker={speakerLabel(moment.speaker)}
              time={clock(moment.offset_ms)}
              reason="The transcript contradicts this claim."
              evidence={top.evidence.map((e) => ({ time: clock(e.offset_ms), who: speakerLabel(e.speaker), text: e.quote }))}
            />
          </div>
        </section>
      ) : (
        <p className="pub__lede" role="status">
          No contradicted claims in this run.
        </p>
      )}

      <div className="pub__cta">
        <p>Find out what your agent says when a caller pushes back.</p>
        <Cta />
      </div>
    </main>
  );
}
