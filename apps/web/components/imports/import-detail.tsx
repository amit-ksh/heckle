"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { Badge, Button, Eyebrow, Frame, JudgingLoader, Severity, Tabs, TranscriptTurn, Verdict, type Outcome } from "@heckle/ui";
import { SelectField } from "@/components/agents/controls";
import { ReceiptCard } from "@/components/calls/receipt-card";
import { clock, severityRank, TERMINAL_CALL } from "@/components/runs/format";
import { PageHeader } from "@/components/shell/page-header";
import { QueryState } from "@/components/shell/query-state";
import { ApiError, type Schemas } from "@/lib/api/client";
import { useCreateScenarioFromImport, useGetCallImport, useListGauntlets } from "@/lib/api/hooks";
import { usePermissions } from "@/lib/auth/permissions";
import { Redacted } from "./redacted";
import "@/components/runs/runs.css";
import "@/components/agents/agents.css";
import "@/components/settings/settings-sections.css";

type S = Schemas;

/** /imports/[id]: polls until the call is judged, then shows the redacted transcript, receipts and "Turn into scenario". */
export function ImportDetail({ id }: { id: string }) {
  const q = useGetCallImport(id, { poll: true });
  return <QueryState query={q}>{(c) => <Body call={c} />}</QueryState>;
}

function Body({ call }: { call: S["CallImport"] }) {
  const finished = TERMINAL_CALL.includes(call.status);
  const [tab, setTab] = useState<"receipts" | "transcript">("receipts");
  const claims = useMemo(
    () =>
      [...call.claims].sort(
        (a, b) => Number(b.outcome === "contradicted") - Number(a.outcome === "contradicted") || severityRank(a.severity) - severityRank(b.severity) || a.offset_ms - b.offset_ms,
      ),
    [call.claims],
  );
  const counts = call.claim_counts;

  return (
    <>
      <PageHeader
        index="001"
        eyebrow="Imported call"
        title={call.scenario_title}
        description="A real call you imported. Personal data was redacted before analysis."
        actions={
          <Button as={Link} href={`/agents/${call.agent_id}`} variant="ghost">
            Back to agent
          </Button>
        }
      />
      {!finished ? (
        <div className="progress" data-testid="import-judging" role="status" aria-live="polite">
          <JudgingLoader label="Judging the call…" index="001" />
          <p className="muted">Checking each claim the agent made against the transcript. This page updates when it is done.</p>
        </div>
      ) : (
        <section className="cd" aria-label="Imported call">
          <header className="cd__head">
            <Eyebrow>{call.heckler_name}</Eyebrow>
            <div className="cd__meta">
              {call.verdict ? <Verdict outcome={call.verdict as Outcome} /> : <Badge>{call.status.replace(/_/g, " ")}</Badge>}
              <span className="hk-mono">{`${counts.contradicted} contradicted · ${counts.unverified} unverified · ${counts.consistent} consistent`}</span>
            </div>
            {call.summary ? <p className="cd__summary">{call.summary}</p> : null}
            {call.purged_at ? <p className="set__note">The audio and some transcript text were deleted under your retention settings.</p> : null}
          </header>

          <Tabs
            label="Imported call"
            value={tab}
            onChange={(t) => setTab(t as "receipts" | "transcript")}
            items={[
              { id: "receipts", label: "Receipts", count: call.claims.length },
              { id: "transcript", label: "Transcript" },
            ]}
          />
          <div className="cd__panel" role="tabpanel" aria-label={tab}>
            {tab === "receipts" ? (
              claims.length ? (
                <div className="cd__stack">
                  {call.verdicts.length ? (
                    <ul className="cd__verdicts" aria-label="Verdicts">
                      {call.verdicts.map((v) => (
                        <li key={v.id}>
                          <Verdict outcome={v.outcome as Outcome} />
                          <span className="hk-mono">{v.dimension.replace(/_/g, " ")}</span>
                          {v.severity ? <Severity level={v.severity} /> : null}
                          <span className="cd__why">{v.explanation}</span>
                        </li>
                      ))}
                    </ul>
                  ) : null}
                  {claims.map((c) => (
                    <ReceiptCard key={c.id} claim={c} turns={call.turns} open={c.outcome === "contradicted"} onLocked={() => undefined} />
                  ))}
                </div>
              ) : (
                <Frame bare className="cd__empty">
                  <p>No claims were checked in this call.</p>
                </Frame>
              )
            ) : (
              <div className="cd__transcript" role="list" aria-label="Transcript">
                {call.turns.map((t) => {
                  const flagged = call.claims.find((c) => c.turn_id === t.id && c.outcome === "contradicted");
                  return (
                    <div key={t.id} id={`turn-${t.id}`} role="listitem" className="cd__turn">
                      <TranscriptTurn
                        speaker={t.speaker}
                        name={t.speaker === "heckler" ? "Caller" : "Agent"}
                        time={clock(t.start_ms)}
                        flagged={!!flagged}
                        note={flagged ? `Contradicted: ${flagged.reasoning}` : undefined}
                        noteKind={flagged ? "finding" : undefined}
                      >
                        <Redacted text={t.text} />
                      </TranscriptTurn>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
          <TurnIntoScenario call={call} />
        </section>
      )}
    </>
  );
}

/** Drafts a scenario from the call into a gauntlet, then links to it. */
function TurnIntoScenario({ call }: { call: S["CallImport"] }) {
  const gauntlets = useListGauntlets({ agentId: call.agent_id });
  const make = useCreateScenarioFromImport(call.id);
  const { can, why } = usePermissions();
  const ready = (gauntlets.data?.items ?? []).filter((g) => g.generation_status === "ready");
  const [choice, setChoice] = useState("");
  const gauntletId = choice || ready[0]?.id || "";
  const made = make.data;
  const linkedGauntlet = made?.gauntlet_id ?? gauntletId;

  return (
    <Frame className="step" ticks={false} style={{ marginTop: "var(--space-5)" }}>
      <Eyebrow index="003">Turn into scenario</Eyebrow>
      <div className="stack" style={{ marginTop: "var(--space-4)" }}>
        <p className="set__note">Heckle drafts a scenario that reproduces this conversation, so a production failure can become a locked test.</p>
        {made || call.drafted_scenario_id ? (
          <p className="live-note" role="status" data-testid="scenario-made">
            Scenario drafted.{" "}
            {linkedGauntlet ? (
              <Link className="hk-link" href={`/gauntlets/${linkedGauntlet}`}>
                Open the gauntlet
              </Link>
            ) : null}
          </p>
        ) : ready.length === 0 && !gauntlets.isPending ? (
          <p className="set__note">This agent has no ready gauntlet yet. Generate one first, then come back.</p>
        ) : (
          <form
            className="row"
            style={{ alignItems: "flex-end" }}
            aria-label="Turn into scenario"
            onSubmit={(e) => {
              e.preventDefault();
              if (gauntletId) make.mutate({ gauntlet_id: gauntletId });
            }}
          >
            <SelectField label="Add to gauntlet" value={gauntletId} onChange={(e) => setChoice(e.target.value)} disabled={gauntlets.isPending || make.isPending}>
              {ready.map((g) => (
                <option key={g.id} value={g.id}>
                  {g.name}
                </option>
              ))}
            </SelectField>
            <Button type="submit" variant="primary" icon="bolt" loading={make.isPending} disabled={!can("tester") || !gauntletId} title={can("tester") ? undefined : why("tester")}>
              Turn into scenario
            </Button>
          </form>
        )}
        {make.isError ? (
          <p className="hk-field__error" role="alert">
            {make.error instanceof ApiError ? make.error.message : "Couldn't draft the scenario."}
          </p>
        ) : null}
      </div>
    </Frame>
  );
}
