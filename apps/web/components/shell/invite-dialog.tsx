"use client";

import { useState } from "react";
import { Badge, Button, Eyebrow, Field, Skeleton } from "@heckle/ui";
import { SelectField } from "@/components/agents/controls";
import { Drawer } from "@/components/gauntlets/overlay";
import { ApiError, type Schemas } from "@/lib/api/client";
import { useCreateInvite, useListInvites, useRevokeInvite } from "@/lib/api/hooks";
import { ROLE_LABEL, type Role } from "@/lib/auth/permissions";
import { EMAIL_RE } from "@/lib/auth/use-auth-flow";

const ROLES: Role[] = ["admin", "tester", "viewer"];
const when = (iso: string) => new Date(iso).toLocaleDateString(undefined, { month: "short", day: "numeric" });

const errorText = (e: unknown) => (e instanceof ApiError ? e.message : "Something went wrong. Check your connection and try again.");

/** The invite link, to copy and send yourself: Heckle doesn't send email. */
function InviteLink({ invite }: { invite: Schemas["InviteCreated"] }) {
  const [copied, setCopied] = useState(false);
  async function copy() {
    try {
      await navigator.clipboard.writeText(invite.url);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  }
  return (
    <div className="invite__link" data-testid="invite-link">
      <p className="lede">
        Invite for <b>{invite.email}</b> created. Heckle doesn&apos;t send email, so copy this link and send it to them. It works only for that email address.
      </p>
      <Field label="Invite link" name="invite-url" mono readOnly value={invite.url} onFocus={(e) => e.currentTarget.select()} />
      <div>
        <Button variant="primary" icon={copied ? "check" : undefined} onClick={() => void copy()}>
          {copied ? "Copied" : "Copy link"}
        </Button>
      </div>
    </div>
  );
}

/** Invite people to the current (shared) workspace by email and role, and manage the pending invites. */
export function InviteDialog({ onClose }: { onClose: () => void }) {
  const invites = useListInvites();
  const create = useCreateInvite();
  const revoke = useRevokeInvite();
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<Role>("tester");
  const [fieldError, setFieldError] = useState<string | null>(null);
  const [created, setCreated] = useState<Schemas["InviteCreated"] | null>(null);

  function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!EMAIL_RE.test(email.trim())) {
      setFieldError("Enter a valid email address.");
      return;
    }
    setFieldError(null);
    setCreated(null);
    create.mutate(
      { email: email.trim(), role },
      {
        onSuccess: (inv) => {
          setCreated(inv);
          setEmail("");
        },
      },
    );
  }

  return (
    <Drawer label="Invite people" onClose={onClose}>
      <Eyebrow>Members</Eyebrow>
      <h3>Invite people</h3>
      <p className="lede">Choose their role. Admins manage members, testers edit and run, viewers read.</p>
      <form className="invite" onSubmit={submit} noValidate aria-label="Invite a member">
        <Field label="Email address" type="email" name="invite-email" value={email} onChange={(e) => setEmail(e.target.value)} error={fieldError ?? undefined} placeholder="name@company.com" autoComplete="off" />
        <SelectField label="Role" value={role} onChange={(e) => setRole(e.target.value as Role)}>
          {ROLES.map((r) => (
            <option key={r} value={r}>
              {ROLE_LABEL[r]}
            </option>
          ))}
        </SelectField>
        {create.isError ? (
          <p className="notice notice--error" role="alert" data-testid="invite-error">
            {errorText(create.error)}
          </p>
        ) : null}
        <div>
          <Button type="submit" variant="primary" icon="plus" loading={create.isPending}>
            Create invite link
          </Button>
        </div>
      </form>
      {created ? <InviteLink invite={created} /> : null}
      <section>
        <h4>Pending invites</h4>
        {invites.isPending ? (
          <Skeleton height={48} />
        ) : invites.isError ? (
          <p className="set__note" role="alert">
            {errorText(invites.error)}
          </p>
        ) : invites.data.length === 0 ? (
          <p className="set__note">No pending invites.</p>
        ) : (
          <ul className="invite__list" aria-label="Pending invites">
            {invites.data.map((inv) => (
              <li key={inv.id}>
                <span>
                  <b>{inv.email}</b> <Badge>{ROLE_LABEL[inv.role]}</Badge> <span className="muted">expires {when(inv.expires_at)}</span>
                </span>
                <Button variant="ghost" size="s" loading={revoke.isPending && revoke.variables === inv.id} aria-label={`Revoke invite for ${inv.email}`} onClick={() => revoke.mutate(inv.id)}>
                  Revoke
                </Button>
              </li>
            ))}
          </ul>
        )}
        {revoke.isError ? (
          <p className="set__note" role="alert">
            {errorText(revoke.error)}
          </p>
        ) : null}
      </section>
    </Drawer>
  );
}
