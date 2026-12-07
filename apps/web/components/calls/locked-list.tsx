"use client";

import Link from "next/link";
import { useId, useState } from "react";
import { Badge, Button, Eyebrow, Frame, Verdict } from "@heckle/ui";
import { ConfirmDialog } from "@/components/gauntlets/overlay";
import { usePermissions } from "@/lib/auth/permissions";
import { SelectField } from "@/components/agents/controls";
import { RESULT_LABEL, VerifyResult } from "@/components/locked/verify-result";
import { useVersionOptions, versionName } from "@/components/locked/use-versions";
import { clock, idx } from "@/components/runs/format";
import { EmptyState } from "@/components/shell/empty-state";
import { QueryState } from "@/components/shell/query-state";
import type { Schemas } from "@/lib/api/client";
import { ApiError } from "@/lib/api/client";
import { useDeleteLockedTest, useListFindings, useListLockedTests, useVerifyLockedTest } from "@/lib/api/hooks";
import "@/components/locked/locked.css";

type S = Schemas;

const VERDICT: Record<Exclude<S["VerificationResult"], "connection_failed">, "fix-verified" | "still-failing" | "new-failure"> = {
  fix_verified: "fix-verified",
  still_failing: "still-failing",
  new_failure: "new-failure",
};

export function LockedList() {
  const q = useListLockedTests();
  return (
    <QueryState query={q}>
      {({ items }) =>
        items.length === 0 ? (
          <EmptyState
            icon="lock"
            title="No locked tests yet"
            body="Lock a finding to keep its heckler and failing moment as a test you can rerun after every fix."
            action={{ label: "See findings", href: "/findings" }}
          />
        ) : (
          <ul className="lk-list" aria-label="Locked tests">
            {items.map((t) => (
              <li key={t.id} id={`test-${t.id}`} data-testid="locked-test">
                <LockedRow test={t} />
              </li>
            ))}
          </ul>
        )
      }
    </QueryState>
  );
}

function LockedRow({ test }: { test: S["LockedTest"] }) {
  const findings = useListFindings();
  const { options } = useVersionOptions();
  const failedOn = findings.data?.items.find((f) => f.id === test.source_finding_id)?.agent_version_id;
  // The "before" side of a verification is the version the failure was first seen on.
  const failedLabel = test.latest_verification?.before.agent_version_label ?? options.find((o) => o.id === failedOn)?.label;
  // A verification whose call never connected judged nothing, so the test still reads as not verified.
  const latest = test.latest_verification?.outcome;
  const outcome = latest && latest !== "connection_failed" ? latest : null;
  const moment = test.failing_moment.evidence[test.failing_moment.evidence.length - 1];

  const [open, setOpen] = useState(false);
  const panelId = useId();
  const { can, why } = usePermissions();
  const del = useDeleteLockedTest();
  const [confirmDelete, setConfirmDelete] = useState(false);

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
        {can("tester") ? (
          <Button variant={open ? "secondary" : "primary"} icon="check" aria-expanded={open} aria-controls={panelId} onClick={() => setOpen((v) => !v)}>
            Verify on version…
          </Button>
        ) : null}
        <Button as={Link} href={`/findings`} variant="ghost" size="s">
          See the finding
        </Button>
        <Button variant="danger" size="s" icon="cross" disabled={!can("tester")} title={can("tester") ? undefined : why("tester")} aria-label={`Delete locked test: ${test.scenario.title}`} onClick={() => setConfirmDelete(true)}>
          Delete
        </Button>
      </div>
      {del.isError ? (
        <p className="hk-field__error" role="alert">
          {del.error instanceof ApiError ? del.error.message : "Couldn't delete the locked test."}
        </p>
      ) : null}
      {confirmDelete ? (
        <ConfirmDialog
          danger
          title="Delete this locked test?"
          body="The heckler, the failing moment and the evidence it kept are removed. CI checks and verifications no longer replay it. This can't be undone."
          confirmLabel="Delete locked test"
          onCancel={() => setConfirmDelete(false)}
          onConfirm={() => del.mutate(test.id, { onSettled: () => setConfirmDelete(false) })}
        />
      ) : null}
      {open ? (
        <div id={panelId} className="lk__panel">
          <VerifyForm test={test} agentId={options.find((o) => o.id === failedOn)?.agentId} />
        </div>
      ) : null}
    </Frame>
  );
}

function VerifyForm({ test, agentId }: { test: S["LockedTest"]; agentId?: string }) {
  const all = useVersionOptions();
  const isPending = all.isPending;
  const options = all.options.filter((o) => !agentId || o.agentId === agentId);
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
      {started ? <VerifyResult key={started.id} id={started.id} versionLabel={started.label} /> : null}
    </div>
  );
}
