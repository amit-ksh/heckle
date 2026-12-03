"use client";

import Link from "next/link";
import { useId, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Badge, Button, Eyebrow, Frame, Verdict } from "@heckle/ui";
import { SelectField } from "@/components/agents/controls";
import { latestVerificationKey, RESULT_LABEL, VerifyResult } from "@/components/locked/verify-result";
import { useVersionOptions, versionName } from "@/components/locked/use-versions";
import { clock, idx } from "@/components/runs/format";
import { EmptyState } from "@/components/shell/empty-state";
import type { Schemas } from "@/lib/api/client";
import { ApiError } from "@/lib/api/client";
import { qk, useListFindings, useVerifyLockedTest } from "@/lib/api/hooks";
import "@/components/locked/locked.css";

type S = Schemas;

const VERDICT: Record<S["VerificationResult"], "fix-verified" | "still-failing" | "new-failure"> = {
  fix_verified: "fix-verified",
  still_failing: "still-failing",
  new_failure: "new-failure",
};

/**
 * The contract has no "list locked tests" operation, and findings have no "locked" status, so this
 * shows the tests locked in this browser session (written to the cache by the lock flow). Once a list
 * operation exists, swap the queryFn.
 */
export function LockedList() {
  const qc = useQueryClient();
  const q = useQuery({
    queryKey: qk.lockedTests,
    queryFn: () => qc.getQueryData<S["LockedTest"][]>(qk.lockedTests) ?? [],
    staleTime: Infinity,
  });
  const items = q.data ?? [];
  if (items.length === 0) {
    return (
      <>
        <EmptyState
          icon="lock"
          title="No locked tests yet"
          body="Lock a finding to keep its heckler and failing moment as a test you can rerun after every fix."
          action={{ label: "See findings", href: "/findings" }}
        />
        <p className="hk-mono live-note">Locked tests from earlier sessions can&apos;t be listed until the API offers a list operation.</p>
      </>
    );
  }
  return (
    <>
      <ul className="lk-list" aria-label="Locked tests">
        {items.map((t) => (
          <li key={t.id} data-testid="locked-test">
            <LockedRow test={t} />
          </li>
        ))}
      </ul>
      <p className="hk-mono live-note">Showing tests locked in this session. The API has no list operation yet.</p>
    </>
  );
}

function LockedRow({ test }: { test: S["LockedTest"] }) {
  const findings = useListFindings();
  const { options } = useVersionOptions();
  const failedOn = findings.data?.items.find((f) => f.id === test.source_finding_id)?.agent_version_id;
  const failedLabel = options.find((o) => o.id === failedOn)?.label;
  const latest = useQuery<S["Verification"] | null>({ queryKey: latestVerificationKey(test.id), queryFn: () => null, enabled: false, staleTime: Infinity });
  const outcome = latest.data?.outcome ?? null;
  const moment = test.failing_moment.evidence[test.failing_moment.evidence.length - 1];

  const [open, setOpen] = useState(false);
  const panelId = useId();

  return (
    <Frame className="lk" ticks={false}>
      <div className="lk__head">
        <Eyebrow index={idx(test.number ?? 0)}>Locked test</Eyebrow>
        {outcome ? <Verdict outcome={VERDICT[outcome]}>{RESULT_LABEL[outcome]}</Verdict> : <Badge>Not verified yet</Badge>}
      </div>
      <h2 className="lk__title">{test.scenario.title}</h2>
      <dl className="lk__facts">
        <div>
          <dt>Claim</dt>
          <dd>{moment ? `“${moment.quote}” at ${clock(moment.offset_ms)}` : "Failing moment recorded."}</dd>
        </div>
        <div>
          <dt>Failed on</dt>
          <dd>{failedLabel ? `Agent ${failedLabel}` : "Unknown version"}</dd>
        </div>
        <div>
          <dt>Heckler</dt>
          <dd>{test.heckler_name}</dd>
        </div>
      </dl>
      <div className="lk__actions">
        <Button variant={open ? "secondary" : "primary"} icon="check" aria-expanded={open} aria-controls={panelId} onClick={() => setOpen((v) => !v)}>
          Verify on version…
        </Button>
        <Button as={Link} href={`/findings`} variant="ghost" size="s">
          See the finding
        </Button>
      </div>
      {open ? (
        <div id={panelId} className="lk__panel">
          <VerifyForm test={test} />
        </div>
      ) : null}
    </Frame>
  );
}

function VerifyForm({ test }: { test: S["LockedTest"] }) {
  const { options, isPending } = useVersionOptions();
  const verify = useVerifyLockedTest(test.id);
  const [choice, setChoice] = useState("");
  const [started, setStarted] = useState<{ id: string; label: string } | null>(null);
  const versionId = choice || options[0]?.id || "";
  const selected = options.find((o) => o.id === versionId);

  function start(e: React.FormEvent) {
    e.preventDefault();
    if (!selected) return;
    setStarted(null);
    verify.mutate(
      { agent_version_id: selected.id, budget_cents: 100 },
      { onSuccess: (v) => setStarted({ id: v.id, label: selected.label }) },
    );
  }

  return (
    <div className="lk__verify">
      <form className="lk__form" onSubmit={start} aria-label="Verify this locked test">
        <SelectField label="Agent version" value={versionId} onChange={(e) => setChoice(e.target.value)} disabled={isPending || verify.isPending}>
          {options.map((o) => (
            <option key={o.id} value={o.id}>
              {versionName(o)}
            </option>
          ))}
        </SelectField>
        <Button type="submit" variant="primary" icon="phone" loading={verify.isPending} disabled={!selected}>
          Verify
        </Button>
      </form>
      {verify.isError ? (
        <p className="hk-field__error" role="alert">
          {verify.error instanceof ApiError ? verify.error.message : "Couldn't start the verification."}
        </p>
      ) : null}
      {started ? <VerifyResult key={started.id} id={started.id} versionLabel={started.label} lockedTestId={test.id} /> : null}
    </div>
  );
}
