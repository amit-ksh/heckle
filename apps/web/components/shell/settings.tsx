"use client";

import { Badge, Button, Frame, Skeleton } from "@heckle/ui";
import { useGetWorkspaceStats } from "@/lib/api/hooks";
import { useAppAuth } from "@/lib/auth/use-app-auth";
import { PageHeader } from "./page-header";
import { ThemeToggle } from "./theme-toggle";
import { Avatar } from "./user-menu";
import "./settings.css";

/**
 * Workspace name, plan and telephony status have no API field yet (contract gaps), so they are
 * shown as read-only text with a note rather than invented values.
 */
export const WORKSPACE_NAME = "Personal workspace";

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
            <dl className="set__rows">
              <Row label="Name">{WORKSPACE_NAME}</Row>
              <Row label="Plan" note="Plan details aren't available from the API yet.">
                <Badge>Not shown yet</Badge>
              </Row>
            </dl>
            <h3 className="set__sub">Usage this week</h3>
            <Usage />
          </div>
        </Frame>

        <Frame label="Telephony" labelIndex="004">
          <div className="set__body">
            <dl className="set__rows">
              <Row label="Calls" note="The API doesn't report whether Twilio is connected, so this assumes simulated calls.">
                <span data-testid="telephony-status">Simulated calls (no Twilio connected)</span>
              </Row>
            </dl>
          </div>
        </Frame>

        <Frame label="Danger zone" labelIndex="005">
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
