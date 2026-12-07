"use client";

import { useEffect, useState } from "react";
import { Badge, Button, Field, Skeleton } from "@heckle/ui";
import { ConfirmDialog } from "@/components/gauntlets/overlay";
import { ApiError } from "@/lib/api/client";
import { useGetWorkspace, useUpdateWorkspace } from "@/lib/api/hooks";
import { usePermissions } from "@/lib/auth/permissions";
import { PLAN_LABEL, PLAN_RETENTION_DAYS, normalisePlan } from "@/lib/billing/plans";
import "@/components/agents/agents.css";
import "./settings-sections.css";

/** Settings → Data and retention (admin): how long recordings and transcripts are kept, and report card redaction. */
export function RetentionSection() {
  const ws = useGetWorkspace();
  const update = useUpdateWorkspace();
  const { can, why } = usePermissions();
  const admin = can("admin");
  const [days, setDays] = useState("");
  const [redact, setRedact] = useState(true);
  const [confirm, setConfirm] = useState(false);
  const [saved, setSaved] = useState(false);

  // Follow the server's value until the admin starts editing.
  const serverDays = ws.data?.retention_days;
  const serverRedact = ws.data?.redact_report_cards;
  useEffect(() => {
    if (serverDays !== undefined) setDays(String(serverDays));
    if (serverRedact !== undefined) setRedact(serverRedact);
  }, [serverDays, serverRedact]);

  if (ws.isPending) return <Skeleton height={140} />;
  if (ws.isError) return <p className="set__note" role="alert">Couldn&apos;t load the workspace settings.</p>;

  const w = ws.data;
  const plan = normalisePlan(w.plan);
  const limit = PLAN_RETENTION_DAYS[plan];
  const parsed = Number(days);
  const valid = Number.isInteger(parsed) && parsed >= 1 && parsed <= limit;
  const shortening = valid && parsed < w.retention_days;
  const dirty = (valid && parsed !== w.retention_days) || redact !== w.redact_report_cards;
  const localError = days !== "" && !valid ? `Enter a whole number of days from 1 to ${limit}. ${PLAN_LABEL[plan]} keeps data for up to ${limit} days.` : undefined;
  const serverError = update.error instanceof ApiError && (update.error.status === 422 || update.error.status === 400) ? update.error.message : undefined;

  function save() {
    setSaved(false);
    update.mutate(
      { ...(parsed !== w.retention_days ? { retention_days: parsed } : {}), ...(redact !== w.redact_report_cards ? { redact_report_cards: redact } : {}) },
      { onSuccess: () => setSaved(true), onSettled: () => setConfirm(false) },
    );
  }

  return (
    <form
      className="ret"
      aria-label="Data and retention"
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        if (!valid || !dirty) return;
        if (shortening) setConfirm(true);
        else save();
      }}
    >
      <p className="set__note">
        Heckle deletes call recordings and transcript text after this many days, and keeps verdicts, claim categories, metrics and costs as totals. Locked tests keep the evidence they need until you delete them.
      </p>
      <div className="ret__row">
        <Field
          label="Keep recordings and transcripts for (days)"
          type="number"
          inputMode="numeric"
          min={1}
          max={limit}
          value={days}
          onChange={(e) => {
            setDays(e.target.value);
            setSaved(false);
          }}
          disabled={!admin}
          title={admin ? undefined : why("admin")}
          hint={`${PLAN_LABEL[plan]} keeps data for up to ${limit} days. You can only go lower.`}
          error={localError ?? serverError}
        />
        <Badge tone="lime">{`${PLAN_LABEL[plan]}: up to ${limit} days`}</Badge>
      </div>
      <label className="ret__toggle">
        <input
          type="checkbox"
          checked={redact}
          disabled={!admin}
          onChange={(e) => {
            setRedact(e.target.checked);
            setSaved(false);
          }}
        />
        <span>
          Redact personal data in report cards
          <small>Phone numbers, emails, card numbers and similar are hidden in anything you share. Personal data in imported calls is always redacted before analysis.</small>
        </span>
      </label>
      {!admin ? <p className="set__note">Only admins can change retention. {why("admin")}</p> : null}
      {update.isError && !serverError ? (
        <p className="hk-field__error" role="alert">
          {update.error instanceof ApiError ? update.error.message : "Couldn't save the settings."}
        </p>
      ) : null}
      {saved ? (
        <p className="live-note" role="status">
          Saved.
        </p>
      ) : null}
      <div className="row">
        <Button type="submit" variant="primary" icon="check" disabled={!admin || !valid || !dirty} loading={update.isPending && !confirm}>
          Save
        </Button>
      </div>
      {confirm ? (
        <ConfirmDialog
          danger
          title={`Keep data for ${parsed} days?`}
          body={`You are shortening retention from ${w.retention_days} to ${parsed} days. Recordings and transcripts older than ${parsed} days will be deleted, and that can't be undone.`}
          confirmLabel="Shorten retention"
          onCancel={() => setConfirm(false)}
          onConfirm={save}
        />
      ) : null}
    </form>
  );
}
