"use client";

import { useState } from "react";
import { Badge, Button, Field, Skeleton } from "@heckle/ui";
import { SelectField } from "@/components/agents/controls";
import { ConfirmDialog, FormDialog } from "@/components/gauntlets/overlay";
import { ALERT_EVENTS, ALERT_EVENT_LABEL, ALERT_KINDS, ALERT_KIND_LABEL } from "@/lib/alerts/events";
import { ApiError, type Schemas } from "@/lib/api/client";
import { useCreateAlertChannel, useDeleteAlertChannel, useListAlertChannels, useTestAlertChannel, useUpdateAlertChannel } from "@/lib/api/hooks";
import { usePermissions } from "@/lib/auth/permissions";
import { GateHeader, SecretBox, SectionError, useFeatureGate } from "./shared";
import "@/components/agents/agents.css";
import "./settings-sections.css";

type Channel = Schemas["AlertChannelView"];
type Kind = Schemas["AlertKind"];
type AlertEvent = Schemas["AlertEvent"];

/** A 400 or 422 carries a message about the URL (private address, not https, malformed); it belongs on that field. */
const urlProblem = (e: unknown): string | undefined => (e instanceof ApiError && (e.status === 400 || e.status === 422) ? e.message : undefined);

function ChannelDialog({ channel, onClose }: { channel: Channel | null; onClose: () => void }) {
  const create = useCreateAlertChannel();
  const update = useUpdateAlertChannel(channel?.id ?? "");
  const [kind, setKind] = useState<Kind>(channel?.kind ?? "slack");
  const [name, setName] = useState(channel?.name ?? "");
  const [url, setUrl] = useState("");
  const [events, setEvents] = useState<AlertEvent[]>(channel?.events ?? ["run.failed", "locked_test.regressed"]);
  const [enabled, setEnabled] = useState(channel?.enabled ?? true);
  const [touched, setTouched] = useState(false);
  const mut = channel ? update : create;
  const created = create.data;

  const errors = {
    name: touched && !name.trim() ? "Give the channel a name." : undefined,
    url: (touched && !channel && !url.trim() ? "Enter the URL Heckle should send to." : undefined) ?? urlProblem(mut.error),
    events: touched && events.length === 0 ? "Pick at least one event." : undefined,
  };

  function submit(e: React.FormEvent) {
    e.preventDefault();
    setTouched(true);
    if (!name.trim() || events.length === 0 || (!channel && !url.trim())) return;
    if (channel) {
      update.mutate({ name: name.trim(), kind, events, enabled, ...(url.trim() ? { target_url: url.trim() } : {}) }, { onSuccess: onClose });
    } else {
      create.mutate({ name: name.trim(), kind, target_url: url.trim(), events, enabled }, { onSuccess: (c) => (c.signing_secret ? undefined : onClose()) });
    }
  }

  if (created?.signing_secret) {
    return (
      <FormDialog title="Signing secret" onClose={onClose} wide>
        <div className="notice" role="status">
          <p>
            <b>Copy it now.</b> Heckle signs each delivery to <b>{created.name}</b> with this secret, in the <code className="hk-mono">X-Heckle-Signature</code> header. It won&apos;t be shown again.
          </p>
        </div>
        <SecretBox value={created.signing_secret} what="signing secret" testId="signing-secret" />
        <div className="row">
          <Button variant="primary" onClick={onClose}>
            I&apos;ve saved it
          </Button>
        </div>
      </FormDialog>
    );
  }

  return (
    <FormDialog title={channel ? `Edit ${channel.name}` : "Add an alert channel"} onClose={onClose}>
      <form className="stack" noValidate onSubmit={submit} aria-label="Alert channel">
        <SelectField label="Type" value={kind} onChange={(e) => setKind(e.target.value as Kind)}>
          {ALERT_KINDS.map((k) => (
            <option key={k} value={k}>
              {ALERT_KIND_LABEL[k]}
            </option>
          ))}
        </SelectField>
        <Field label="Name" value={name} onChange={(e) => setName(e.target.value)} placeholder="#voice-qa" error={errors.name} autoComplete="off" />
        <Field
          label="Webhook URL"
          type="url"
          value={url}
          onChange={(e) => setUrl(e.target.value)}
          placeholder={channel ? "Leave empty to keep the current URL" : "https://hooks.slack.com/services/…"}
          hint={channel ? `Currently ${channel.target_url}` : "Must be a public https address."}
          error={errors.url}
          autoComplete="off"
        />
        <fieldset className="checks" aria-describedby={errors.events ? "events-err" : undefined}>
          <legend>Send an alert when</legend>
          {ALERT_EVENTS.map((ev) => (
            <label key={ev}>
              <input
                type="checkbox"
                checked={events.includes(ev)}
                onChange={(e) => setEvents((cur) => (e.target.checked ? [...cur, ev] : cur.filter((x) => x !== ev)))}
              />
              {ALERT_EVENT_LABEL[ev]}
            </label>
          ))}
          {errors.events ? (
            <span className="hk-field__error" id="events-err" role="alert">
              {errors.events}
            </span>
          ) : null}
        </fieldset>
        <label className="ret__toggle">
          <input type="checkbox" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} />
          <span>Enabled</span>
        </label>
        {mut.isError && !urlProblem(mut.error) ? <SectionError error={mut.error} label="the channel" /> : null}
        <div className="row">
          <Button type="submit" variant="primary" icon={channel ? "check" : "plus"} loading={mut.isPending}>
            {channel ? "Save channel" : "Add channel"}
          </Button>
          <Button type="button" variant="ghost" onClick={onClose}>
            Cancel
          </Button>
        </div>
      </form>
    </FormDialog>
  );
}

type TestState = { kind: "ok" } | { kind: "error"; message: string };

function ChannelRow({ c, canManage, why, onEdit, onDelete }: { c: Channel; canManage: boolean; why: string; onEdit: () => void; onDelete: () => void }) {
  const test = useTestAlertChannel();
  const [result, setResult] = useState<TestState | null>(null);
  return (
    <li className="sset__item" data-testid="alert-channel">
      <div className="sset__main">
        <p className="sset__title">{c.name}</p>
        <div className="sset__meta">
          <Badge>{ALERT_KIND_LABEL[c.kind]}</Badge>
          <code className="hk-mono">{c.target_url}</code>
          {c.enabled ? <Badge tone="pass" icon="check">Enabled</Badge> : <Badge tone="warn">Paused</Badge>}
        </div>
        <div className="sset__meta">{c.events.map((e) => ALERT_EVENT_LABEL[e]).join(" · ")}</div>
        {result?.kind === "ok" ? (
          <p className="live-note" role="status">
            Test sent. It should arrive in a moment.
          </p>
        ) : null}
        {result?.kind === "error" ? (
          <p className="hk-field__error" role="alert">
            {result.message}
          </p>
        ) : null}
      </div>
      <div className="sset__actions">
        <Button
          variant="secondary"
          size="s"
          icon="bolt"
          loading={test.isPending}
          disabled={!canManage}
          title={canManage ? undefined : why}
          aria-label={`Send test to ${c.name}`}
          onClick={() => {
            setResult(null);
            test.mutate(c.id, {
              onSuccess: () => setResult({ kind: "ok" }),
              onError: (e) => setResult({ kind: "error", message: e instanceof ApiError ? e.message : "The test couldn't be sent." }),
            });
          }}
        >
          Send test
        </Button>
        <Button variant="secondary" size="s" icon="list" disabled={!canManage} title={canManage ? undefined : why} aria-label={`Edit ${c.name}`} onClick={onEdit}>
          Edit
        </Button>
        <Button variant="danger" size="s" icon="cross" disabled={!canManage} title={canManage ? undefined : why} aria-label={`Delete ${c.name}`} onClick={onDelete}>
          Delete
        </Button>
      </div>
    </li>
  );
}

/** Settings → Alerts (`alerts`, Team). Slack or generic webhooks for failed runs, regressions, CI and credits. */
export function AlertsSection() {
  const gate = useFeatureGate("alerts");
  const channels = useListAlertChannels({ enabled: gate.allowed });
  const del = useDeleteAlertChannel();
  const { can, why } = usePermissions();
  const canManage = can("admin");
  const [editing, setEditing] = useState<Channel | "new" | null>(null);
  const [deleting, setDeleting] = useState<Channel | null>(null);

  return (
    <div className="sset" data-testid="alerts-section">
      <GateHeader feature="alerts" locked={gate.locked} why="Get a Slack or webhook message when a run fails, a locked test regresses, a CI check fails or credits run low. Alerts are part of the Team plan." />
      {gate.locked ? null : (
        <>
          <div className="sset__head">
            <p className="set__note">Heckle never blocks a run to deliver an alert, and tries again if a delivery fails.</p>
            <Button variant="primary" icon="plus" disabled={!canManage} title={canManage ? undefined : why("admin")} onClick={() => setEditing("new")}>
              Add channel
            </Button>
          </div>
          {!canManage ? <p className="set__note">Only admins can change alert channels. You can see the list.</p> : null}
          {channels.isPending ? (
            <Skeleton height={72} />
          ) : channels.isError ? (
            <SectionError error={channels.error} label="alert channels" />
          ) : channels.data.length === 0 ? (
            <p className="set__note">No channels yet. Add one to hear about failures where your team already looks.</p>
          ) : (
            <ul className="sset__list" aria-label="Alert channels">
              {channels.data.map((c) => (
                <ChannelRow key={c.id} c={c} canManage={canManage} why={why("admin")} onEdit={() => setEditing(c)} onDelete={() => setDeleting(c)} />
              ))}
            </ul>
          )}
          {del.isError ? <SectionError error={del.error} label="alert channels" /> : null}
        </>
      )}
      {editing ? <ChannelDialog channel={editing === "new" ? null : editing} onClose={() => setEditing(null)} /> : null}
      {deleting ? (
        <ConfirmDialog
          danger
          title={`Delete ${deleting.name}?`}
          body="Heckle stops sending alerts to this channel. You can add it again later."
          confirmLabel="Delete channel"
          onCancel={() => setDeleting(null)}
          onConfirm={() => del.mutate(deleting.id, { onSettled: () => setDeleting(null) })}
        />
      ) : null}
    </div>
  );
}
