"use client";

import { useState } from "react";
import { Badge, Button, Field, Skeleton } from "@heckle/ui";
import { ConfirmDialog, FormDialog } from "@/components/gauntlets/overlay";
import { ApiError, type Schemas } from "@/lib/api/client";
import { useCreateApiKey, useListApiKeys, useRevokeApiKey } from "@/lib/api/hooks";
import { usePermissions } from "@/lib/auth/permissions";
import { CopyButton, GateHeader, SectionError, SecretBox, useFeatureGate } from "./shared";
import "@/components/agents/agents.css";
import "./settings-sections.css";

type Key = Schemas["ApiKeyView"];

const day = (iso: string) => new Date(iso).toISOString().slice(0, 10);

/** The workflow a repository adds, matching apps/api/examples/github-action (copied into the repository). */
export const WORKFLOW_SNIPPET = `name: Heckle CI gate
on:
  pull_request:

jobs:
  heckle:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: ./examples/github-action
        with:
          api-url: \${{ vars.HECKLE_API_URL }}
          api-key: \${{ secrets.HECKLE_API_KEY }}
          agent-id: \${{ vars.HECKLE_AGENT_ID }}
          timeout-minutes: '10'
`;

/** Shown once: the secret exists only in this dialog's state. Closing it drops it for good. */
function CreateKeyDialog({ onClose }: { onClose: () => void }) {
  const create = useCreateApiKey();
  const [name, setName] = useState("");
  const [touched, setTouched] = useState(false);
  const made = create.data;
  const nameError = touched && !name.trim() ? "Give the key a name, such as the repository it is for." : undefined;

  if (made) {
    return (
      <FormDialog title="Your new API key" onClose={onClose} wide>
        <div className="notice" role="status">
          <p>
            <b>Copy it now.</b> This is the only time the full key is shown. After you close this, only the prefix <code className="hk-mono">{made.prefix}</code> is kept.
          </p>
        </div>
        <SecretBox value={made.key} what="API key" testId="new-api-key" />
        <div className="row">
          <Button variant="primary" onClick={onClose}>
            I&apos;ve saved it
          </Button>
        </div>
      </FormDialog>
    );
  }

  return (
    <FormDialog title="Create an API key" onClose={onClose}>
      <form
        className="stack"
        noValidate
        onSubmit={(e) => {
          e.preventDefault();
          setTouched(true);
          if (name.trim()) create.mutate({ name: name.trim() });
        }}
      >
        <Field label="Key name" value={name} onChange={(e) => setName(e.target.value)} placeholder="GitHub Actions" error={nameError} autoComplete="off" />
        {create.isError ? (
          <p className="hk-field__error" role="alert">
            {create.error instanceof ApiError ? create.error.message : "Couldn't create the key."}
          </p>
        ) : null}
        <div className="row">
          <Button type="submit" variant="primary" icon="plus" loading={create.isPending}>
            Create key
          </Button>
          <Button type="button" variant="ghost" onClick={onClose}>
            Cancel
          </Button>
        </div>
      </form>
    </FormDialog>
  );
}

function KeyRow({ k, canManage, why, onRevoke }: { k: Key; canManage: boolean; why: string; onRevoke: () => void }) {
  const revoked = !!k.revoked_at;
  return (
    <li className={`sset__item${revoked ? " is-revoked" : ""}`} data-testid="api-key" data-revoked={revoked}>
      <div className="sset__main">
        <p className="sset__title">{k.name}</p>
        <div className="sset__meta">
          <code className="hk-mono" data-testid="api-key-prefix">{`${k.prefix}…`}</code>
          <span>{`Created ${day(k.created_at)}`}</span>
          <span>{k.last_used_at ? `Last used ${day(k.last_used_at)}` : "Never used"}</span>
          {revoked ? <Badge tone="fail" icon="cross">{`Revoked ${day(k.revoked_at!)}`}</Badge> : <Badge tone="pass" icon="check">Active</Badge>}
        </div>
      </div>
      {!revoked ? (
        <div className="sset__actions">
          <Button variant="danger" size="s" icon="cross" disabled={!canManage} title={canManage ? undefined : why} aria-label={`Revoke ${k.name}`} onClick={onRevoke}>
            Revoke
          </Button>
        </div>
      ) : null}
    </li>
  );
}

function SetupPanel() {
  return (
    <div className="sset" data-testid="ci-setup">
      <h3 className="set__sub">Set up the CI gate</h3>
      <p className="set__note">
        Copy <code className="hk-mono">examples/github-action/</code> into your repository, save a key as the repository secret <code className="hk-mono">HECKLE_API_KEY</code>, and set the variables{" "}
        <code className="hk-mono">HECKLE_API_URL</code> and <code className="hk-mono">HECKLE_AGENT_ID</code>. A check replays the agent&apos;s locked tests and fails the build when one regresses.
      </p>
      {/* eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- a scrollable region must be keyboard focusable */}
      <pre className="snippet" tabIndex={0} aria-label="GitHub Action workflow">
        {WORKFLOW_SNIPPET}
      </pre>
      <div>
        <CopyButton text={WORKFLOW_SNIPPET} label="Copy workflow" what="GitHub Action workflow" />
      </div>
      <p className="set__note">GitHub doesn&apos;t give repository secrets to pull requests from forks, so the check only runs for branches in your own repository.</p>
    </div>
  );
}

/** Settings → API keys and CI (`ci_gate`, Team). Admins manage keys; everyone else sees the list read-only. */
export function ApiKeysSection() {
  const gate = useFeatureGate("ci_gate");
  const keys = useListApiKeys({ enabled: gate.allowed });
  const revoke = useRevokeApiKey();
  const { can, why } = usePermissions();
  const canManage = can("admin");
  const [creating, setCreating] = useState(false);
  const [revoking, setRevoking] = useState<Key | null>(null);

  return (
    <div className="sset" data-testid="api-keys-section">
      <GateHeader feature="ci_gate" locked={gate.locked} why="Replay your locked tests on every pull request and stop a release when one regresses. Create API keys for your CI on the Team plan." />
      {gate.locked ? null : (
        <>
          <div className="sset__head">
            <p className="set__note">Keys let CI start checks for this workspace. They are shown in full once, when you create them.</p>
            <Button variant="primary" icon="plus" disabled={!canManage} title={canManage ? undefined : why("admin")} onClick={() => setCreating(true)}>
              Create key
            </Button>
          </div>
          {!canManage ? <p className="set__note">Only admins can create or revoke keys. You can see the list.</p> : null}
          {keys.isPending ? (
            <Skeleton height={72} />
          ) : keys.isError ? (
            <SectionError error={keys.error} label="API keys" />
          ) : keys.data.length === 0 ? (
            <p className="set__note">No keys yet. Create one to connect your CI.</p>
          ) : (
            <ul className="sset__list" aria-label="API keys">
              {keys.data.map((k) => (
                <KeyRow key={k.id} k={k} canManage={canManage} why={why("admin")} onRevoke={() => setRevoking(k)} />
              ))}
            </ul>
          )}
          {revoke.isError ? <SectionError error={revoke.error} label="API keys" /> : null}
          <SetupPanel />
        </>
      )}
      {creating ? <CreateKeyDialog onClose={() => setCreating(false)} /> : null}
      {revoking ? (
        <ConfirmDialog
          danger
          title={`Revoke ${revoking.name}?`}
          body="Anything using this key stops working straight away. This can't be undone; create a new key if you need one."
          confirmLabel="Revoke key"
          onCancel={() => setRevoking(null)}
          onConfirm={() => revoke.mutate(revoking.id, { onSettled: () => setRevoking(null) })}
        />
      ) : null}
    </div>
  );
}
