"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import { Badge, BootLoader, Button, Eyebrow, Frame, Icon, Logo, Skeleton } from "@heckle/ui";
import { ApiError } from "@/lib/api/client";
import { useAcceptInvite, usePreviewInvite } from "@/lib/api/hooks";
import { HOME_PATH, SIGN_IN_PATH, SIGN_UP_PATH, invitePath } from "@/lib/auth/config";
import { ROLE_LABEL } from "@/lib/auth/permissions";
import { useAppAuth } from "@/lib/auth/use-app-auth";
import { setSelectedWorkspace } from "@/lib/auth/workspace-selection";
import "./invite.css";

export type InviteProblem = "revoked" | "used" | "expired" | "mismatch" | "invalid" | "failed";

/** What went wrong with an invite link, from the API's error codes (`invite_revoked`, `invite_used`, `invite_expired`, 403 forbidden, 404). */
export function inviteProblem(e: unknown): InviteProblem {
  if (!(e instanceof ApiError)) return "failed";
  switch (e.code) {
    case "invite_revoked":
      return "revoked";
    case "invite_used":
      return "used";
    case "invite_expired":
      return "expired";
  }
  if (e.status === 403) return "mismatch";
  if (e.status === 404 || e.status === 410) return "invalid";
  return "failed";
}

export const PROBLEM_COPY: Record<InviteProblem, { title: string; body: string }> = {
  revoked: { title: "This invite was revoked", body: "An admin cancelled it. Ask them to send you a new one." },
  used: { title: "This invite was already used", body: "Each invite link works once. If that wasn't you, ask an admin for a new one." },
  expired: { title: "This invite has expired", body: "Invite links last a few days. Ask an admin for a new one." },
  mismatch: { title: "This invite is for a different email", body: "It was sent to another address. Sign in with that account to accept it, or ask an admin to invite the email you use." },
  invalid: { title: "We can't find this invite", body: "Check that you copied the whole link, or ask an admin for a new one." },
  failed: { title: "Couldn't load this invite", body: "Check your connection and try again." },
};

function Shell({ children }: { children: React.ReactNode }) {
  return (
    <main className="invitepg" id="main">
      <Frame label="Invitation" labelIndex="001" className="invitepg__card">
        <div className="invitepg__body">
          <Logo size={24} />
          {children}
        </div>
      </Frame>
    </main>
  );
}

function Problem({ problem, onSwitch }: { problem: InviteProblem; onSwitch?: () => void }) {
  const copy = PROBLEM_COPY[problem];
  return (
    <div className="invitepg__stack" role="alert" data-testid={`invite-${problem}`}>
      <h1 className="invitepg__title">{copy.title}</h1>
      <p className="invitepg__lede">
        <Icon name="alert" size={16} /> {copy.body}
      </p>
      <div className="hk-row">
        {problem === "mismatch" && onSwitch ? (
          <Button variant="primary" onClick={onSwitch}>
            Use another account
          </Button>
        ) : null}
        <Button as={Link} href={HOME_PATH} variant="secondary">
          Go to Heckle
        </Button>
      </div>
    </div>
  );
}

/** `/invite/[token]`: sign in if needed, preview the invite, accept it, land in the workspace. */
export function InviteView({ token }: { token: string }) {
  const auth = useAppAuth();
  const router = useRouter();
  const qc = useQueryClient();
  const signedIn = auth.isLoaded && auth.isSignedIn;
  const preview = usePreviewInvite(token, signedIn);
  const accept = useAcceptInvite();

  if (!auth.isLoaded) return <BootLoader label="Loading your invitation" height={480} />;

  if (!auth.isSignedIn) {
    const next = `?redirect_url=${encodeURIComponent(invitePath(token))}`;
    return (
      <Shell>
        <div className="invitepg__stack">
          <Eyebrow index="002">You&apos;re invited</Eyebrow>
          <h1 className="invitepg__title">Join a team on Heckle</h1>
          <p className="invitepg__lede">Sign in, or create an account with the email address this invite was sent to, and you&apos;ll come straight back here to accept it.</p>
          <div className="hk-row">
            <Button as={Link} href={`${SIGN_IN_PATH}${next}`} variant="primary" arrow>
              Sign in
            </Button>
            <Button as={Link} href={`${SIGN_UP_PATH}${next}`} variant="secondary">
              Create an account
            </Button>
          </div>
        </div>
      </Shell>
    );
  }

  if (preview.isPending) {
    return (
      <Shell>
        <Skeleton height={160} />
      </Shell>
    );
  }
  if (preview.isError) {
    return (
      <Shell>
        <Problem problem={inviteProblem(preview.error)} onSwitch={() => void auth.signOut()} />
      </Shell>
    );
  }

  const inv = preview.data;
  if (!inv.email_matches) {
    return (
      <Shell>
        <Problem problem="mismatch" onSwitch={() => void auth.signOut()} />
      </Shell>
    );
  }

  const onAccept = () =>
    accept.mutate(token, {
      onSuccess: (ws) => {
        setSelectedWorkspace(ws.id);
        void qc.invalidateQueries();
        router.push(HOME_PATH);
      },
    });

  return (
    <Shell>
      <div className="invitepg__stack">
        <Eyebrow index="002">You&apos;re invited</Eyebrow>
        <h1 className="invitepg__title" data-testid="invite-workspace">
          {inv.workspace_name}
        </h1>
        <p className="invitepg__lede">
          {inv.inviter_name ? <b>{inv.inviter_name}</b> : "An admin"} invited you to join as <Badge>{ROLE_LABEL[inv.role]}</Badge>.
        </p>
        {accept.isError ? <Problem problem={inviteProblem(accept.error)} onSwitch={() => void auth.signOut()} /> : null}
        <div className="hk-row">
          <Button variant="primary" arrow loading={accept.isPending} onClick={onAccept}>
            Accept invite
          </Button>
          <Button as={Link} href={HOME_PATH} variant="ghost">
            Not now
          </Button>
        </div>
      </div>
    </Shell>
  );
}
