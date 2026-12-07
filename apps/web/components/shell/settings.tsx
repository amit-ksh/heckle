"use client";

import { Badge, Button, Frame, Skeleton } from "@heckle/ui";
import { useGetWorkspace, useGetWorkspaceStats, useListMembers } from "@/lib/api/hooks";
import { ROLE_LABEL } from "@/lib/auth/permissions";
import { useWorkspaces } from "@/lib/auth/use-workspaces";
import { AlertsSection } from "@/components/settings/alerts";
import { ApiKeysSection } from "@/components/settings/api-keys";
import { RetentionSection } from "@/components/settings/retention";
import { BillingSection } from "@/components/billing/billing-section";
import { PLAN_LABEL, normalisePlan } from "@/lib/billing/plans";
import { InviteDialog } from "./invite-dialog";
import { useAppAuth } from "@/lib/auth/use-app-auth";
import { PageHeader } from "./page-header";
import { ThemeToggle } from "./theme-toggle";
import { Avatar } from "./user-menu";
import "./settings.css";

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
  const admin = me.data?.role === "admin";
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
              </tr>
            </thead>
            <tbody>
              {q.data.map((m) => (
                <tr key={m.id}>
                  <th scope="row">{m.name ?? "Unnamed"}</th>
                  <td>{m.email ?? "-"}</td>
                  <td>
                    <Badge tone={ROLE_TONE[m.role]}>{ROLE_LABEL[m.role]}</Badge>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {admin ? (
        <div className="set__actions">
          <Button variant="secondary" icon="users" onClick={ws.openOrganisationProfile}>
            Invite and manage
          </Button>
          {!ws.isOrganisation ? <span className="set__note">You&apos;re in a personal workspace. Switch to an organisation to invite people.</span> : null}
        </div>
      ) : (
        <p className="set__note">Only admins can invite people or change roles.</p>
      )}
      <InviteDialog />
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
  const { user, signOut, manageAccount } = useAppAuth();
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
              <Button variant="secondary" icon="user" onClick={manageAccount}>
                Manage account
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
    </>
  );
}
