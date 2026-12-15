"use client";

import Link from "next/link";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { createPortal } from "react-dom";
import { Badge, Button, Frame, Skeleton } from "@heckle/ui";
import { ConfirmDialog } from "@/components/gauntlets/overlay";
import { ApiError, type Schemas } from "@/lib/api/client";
import { useGetWorkspace, useGetWorkspaceStats, useListMembers, useRemoveMember, useUpdateMember } from "@/lib/api/hooks";
import { ROLE_LABEL, type Role } from "@/lib/auth/permissions";
import { setSelectedWorkspace } from "@/lib/auth/workspace-selection";
import { useWorkspaces } from "@/lib/auth/use-workspaces";
import { usePlan } from "@/lib/billing/use-plan";
import { AlertsSection } from "@/components/settings/alerts";
import { ApiKeysSection } from "@/components/settings/api-keys";
import { RetentionSection } from "@/components/settings/retention";
import { BillingSection } from "@/components/billing/billing-section";
import { PLAN_LABEL, normalisePlan } from "@/lib/billing/plans";
import { AccountDialog } from "./account-dialog";
import { InviteDialog } from "./invite-dialog";
import { useAppAuth } from "@/lib/auth/use-app-auth";
import { PageHeader } from "./page-header";
import { ThemeToggle } from "./theme-toggle";
import { Avatar } from "./user-menu";
import "./settings.css";

const ROLES: Role[] = ["admin", "tester", "viewer"];
const ROLE_TONE = { admin: "lime", tester: "neutral", viewer: "neutral" } as const;
const ROLE_NOTE = {
  admin: "Can do everything, including authorising numbers and managing members.",
  tester: "Can edit and run tests. Can't authorise numbers or manage members.",
  viewer: "Read-only. Can share report cards.",
} as const;

function WorkspaceDetails() {
  const q = useGetWorkspace();
  if (q.isPending) return <Skeleton height={120} />;
  if (q.isError) return <p className="set__note" role="alert">Couldn&apos;t load the workspace.</p>;
  const w = q.data;
  return (
    <dl className="set__rows">
      <Row label="Name">{w.name}</Row>
      <Row label="Plan">
        <Badge>{PLAN_LABEL[normalisePlan(w.plan)]}</Badge>
      </Row>
      <Row label="Your role" note={ROLE_NOTE[w.role]}>
        <span data-testid="my-role"><Badge tone={ROLE_TONE[w.role]}>{ROLE_LABEL[w.role]}</Badge></span>
      </Row>
      <Row label="Members">
        <span className="hk-mono">{w.member_count}</span>
      </Row>
    </dl>
  );
}

function Telephony() {
  const q = useGetWorkspace();
  if (q.isPending) return <Skeleton height={32} />;
  if (q.isError) return <p className="set__note" role="alert">Couldn&apos;t load the telephony mode.</p>;
  return q.data.telephony_mode === "twilio" ? (
    <span data-testid="telephony-status">Twilio (live calls)</span>
  ) : (
    <span data-testid="telephony-status">Simulated calls (no Twilio connected)</span>
  );
}

function Members() {
  const q = useListMembers();
  const me = useGetWorkspace();
  const ws = useWorkspaces();
  const { user } = useAppAuth();
  const { allows } = usePlan();
  const qc = useQueryClient();
  const updateMember = useUpdateMember();
  const removeMember = useRemoveMember();
  const [inviting, setInviting] = useState(false);
  const [removing, setRemoving] = useState<Schemas["MemberView"] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const admin = me.data?.role === "admin";
  const shared = ws.isShared;
  const canManage = admin && shared;
  const rolesPlan = allows("roles");

  const fail = (e: unknown) => setError(e instanceof ApiError ? e.message : "Something went wrong. Try again.");

  function changeRole(m: Schemas["MemberView"], role: Role) {
    setError(null);
    updateMember.mutate({ id: m.id, role }, { onError: fail });
  }

  function confirmRemove() {
    const m = removing;
    if (!m) return;
    const leaving = m.user_id === user?.id;
    setRemoving(null);
    setError(null);
    removeMember.mutate(m.id, {
      onSuccess: () => {
        if (!leaving) return;
        // You left: go back to your personal workspace.
        setSelectedWorkspace(null);
        void qc.invalidateQueries();
      },
      onError: fail,
    });
  }

  return (
    <div className="set__body">
      {q.isPending ? (
        <Skeleton height={120} />
      ) : q.isError ? (
        <p className="set__note" role="alert">Couldn&apos;t load members.</p>
      ) : (
        <div className="set__tablewrap">
          <table className="set__table" aria-label="Members">
            <thead>
              <tr>
                <th scope="col">Name</th>
                <th scope="col">Email</th>
                <th scope="col">Role</th>
                {shared ? (
                  <th scope="col">Actions</th>
                ) : null}
              </tr>
            </thead>
            <tbody>
              {q.data.map((m) => {
                const mine = m.user_id === user?.id;
                return (
                  <tr key={m.id}>
                    <th scope="row">
                      {m.name ?? "Unnamed"}
                      {mine ? <span className="muted"> (you)</span> : null}
                    </th>
                    <td>{m.email ?? "-"}</td>
                    <td>
                      {canManage && rolesPlan ? (
                        <select
                          className="hk-input hk-select set__rolesel"
                          aria-label={`Role for ${m.name ?? m.email ?? "member"}`}
                          value={m.role}
                          disabled={updateMember.isPending}
                          onChange={(e) => changeRole(m, e.target.value as Role)}
                        >
                          {ROLES.map((r) => (
                            <option key={r} value={r}>
                              {ROLE_LABEL[r]}
                            </option>
                          ))}
                        </select>
                      ) : (
                        <Badge tone={ROLE_TONE[m.role]}>{ROLE_LABEL[m.role]}</Badge>
                      )}
                    </td>
                    {shared ? (
                      <td>
                        {mine ? (
                          <Button variant="ghost" size="s" onClick={() => setRemoving(m)}>
                            Leave workspace
                          </Button>
                        ) : canManage ? (
                          <Button variant="ghost" size="s" aria-label={`Remove ${m.name ?? m.email ?? "member"}`} onClick={() => setRemoving(m)}>
                            Remove
                          </Button>
                        ) : null}
                      </td>
                    ) : null}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {error ? (
        <p className="set__note set__note--error" role="alert" data-testid="members-error">
          {error}
        </p>
      ) : null}
      {canManage ? (
        <div className="set__actions">
          <Button variant="secondary" icon="users" onClick={() => setInviting(true)}>
            Invite people
          </Button>
          {!rolesPlan ? (
            <span className="set__note">
              Invites and role changes are on the Team plan. <Link href="/pricing">See plans</Link>
            </span>
          ) : null}
        </div>
      ) : shared ? (
        <p className="set__note">Only admins can invite people or change roles.</p>
      ) : (
        <p className="set__note">You&apos;re in your personal workspace. Create a workspace from the switcher to invite people.</p>
      )}
      {inviting ? createPortal(<InviteDialog onClose={() => setInviting(false)} />, document.body) : null}
      {removing ? (
        <ConfirmDialog
          title={removing.user_id === user?.id ? "Leave this workspace?" : `Remove ${removing.name ?? removing.email ?? "this member"}?`}
          body={removing.user_id === user?.id ? "You'll lose access to its agents and runs until an admin invites you again." : "They'll lose access to this workspace's agents and runs."}
          confirmLabel={removing.user_id === user?.id ? "Leave workspace" : "Remove"}
          danger
          onConfirm={confirmRemove}
          onCancel={() => setRemoving(null)}
        />
      ) : null}
    </div>
  );
}

function Row({ label, children, note }: { label: string; children: React.ReactNode; note?: string }) {
  return (
    <div className="set__row">
      <dt>{label}</dt>
      <dd>
        {children}
        {note ? <span className="set__note">{note}</span> : null}
      </dd>
    </div>
  );
}

function Usage() {
  const stats = useGetWorkspaceStats();
  if (stats.isPending) return <Skeleton height={56} />;
  if (stats.isError) return <p className="set__note" role="alert">Couldn&apos;t load usage this week.</p>;
  const s = stats.data;
  return (
    <dl className="set__stats">
      {(
        [
          ["Runs", s.runs],
          ["Calls", s.calls],
          ["Contradicted claims", s.contradicted],
          ["Fixes verified", s.fixes_verified],
        ] as const
      ).map(([k, v]) => (
        <div key={k}>
          <dt>{k}</dt>
          <dd className="hk-mono">{v}</dd>
        </div>
      ))}
    </dl>
  );
}

export function SettingsView() {
  const { user, signOut } = useAppAuth();
  const [account, setAccount] = useState(false);
  return (
    <>
      <PageHeader index="008" eyebrow="Workspace" title="Settings" description="Your account, how Heckle looks, and this workspace." />
      <div className="set">
        <Frame label="Account" labelIndex="001">
          <div className="set__body">
            <div className="set__who">
              <Avatar name={user?.name ?? "Account"} imageUrl={user?.imageUrl} size={48} />
              <div>
                <p className="set__name">{user?.name ?? "Signed in"}</p>
                <p className="set__note">{user?.email}</p>
              </div>
            </div>
            <div className="set__actions">
              <Button variant="secondary" icon="user" onClick={() => setAccount(true)}>
                Account
              </Button>
              <Button variant="ghost" onClick={() => void signOut()}>
                Sign out
              </Button>
            </div>
          </div>
        </Frame>

        <Frame label="Appearance" labelIndex="002">
          <div className="set__body">
            <p className="set__note">Light or Dark, or follow your device with System.</p>
            <ThemeToggle />
          </div>
        </Frame>

        <Frame label="Workspace" labelIndex="003">
          <div className="set__body">
            <WorkspaceDetails />
            <h3 className="set__sub">Usage this week</h3>
            <Usage />
          </div>
        </Frame>

        <div id="billing" className="set__anchor">
          <Frame label="Billing" labelIndex="004">
            <BillingSection />
          </Frame>
        </div>

        <Frame label="Members" labelIndex="005">
          <Members />
        </Frame>

        <Frame label="Telephony" labelIndex="006">
          <div className="set__body">
            <dl className="set__rows">
              <Row label="Calls">
                <Telephony />
              </Row>
            </dl>
          </div>
        </Frame>

        <div id="ci" className="set__wide">
          <Frame label="API keys and CI" labelIndex="007">
            <div className="set__body">
              <ApiKeysSection />
            </div>
          </Frame>
        </div>

        <div id="alerts" className="set__wide">
          <Frame label="Alerts" labelIndex="008">
            <div className="set__body">
              <AlertsSection />
            </div>
          </Frame>
        </div>

        <div id="retention" className="set__wide">
          <Frame label="Data and retention" labelIndex="009">
            <div className="set__body">
              <RetentionSection />
            </div>
          </Frame>
        </div>

        <Frame label="Danger zone" labelIndex="010">
          <div className="set__body set__danger">
            <div>
              <p className="set__name">Delete workspace</p>
              <p className="set__note">Contact support to delete this workspace and everything in it.</p>
            </div>
            <Button variant="danger" disabled>
              Delete workspace
            </Button>
          </div>
        </Frame>
      </div>
      {account ? createPortal(<AccountDialog onClose={() => setAccount(false)} />, document.body) : null}
    </>
  );
}
