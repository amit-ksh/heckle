"use client";

import { useState } from "react";
import { Badge, Button, Eyebrow, Field } from "@heckle/ui";
import { Drawer } from "@/components/gauntlets/overlay";
import { SelectField } from "@/components/agents/controls";
import { useListMembers } from "@/lib/api/hooks";
import { CLERK_KEY } from "@/lib/auth/config";
import { ROLE_LABEL } from "@/lib/auth/permissions";
import { useMockProfileOpen } from "@/lib/auth/use-workspaces";
import { MOCK_ROLES } from "@/lib/mocks/role";
import type { Role } from "@/lib/auth/permissions";

/**
 * Stand-in for Clerk's <OrganizationProfile> when there are no Clerk keys (mock mode). It looks like the
 * real thing (invite by email with a role, change roles) but nothing is saved. With keys, "Invite and
 * manage" opens Clerk's own profile and this renders nothing.
 */
function MockInvite() {
  const [open, setOpen] = useMockProfileOpen();
  const members = useListMembers();
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<Role>("tester");
  const [sent, setSent] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);
  if (!open) return null;

  function invite(e: React.FormEvent) {
    e.preventDefault();
    if (!/^\S+@\S+\.\S+$/.test(email.trim())) {
      setError("Enter a valid email address.");
      return;
    }
    setError(null);
    setSent((s) => [...s, `${email.trim()} (${ROLE_LABEL[role]})`]);
    setEmail("");
  }

  return (
    <Drawer label="Invite and manage" onClose={() => setOpen(false)}>
      <Eyebrow>Organisation</Eyebrow>
      <h3>Invite and manage</h3>
      <p className="lede">Invite people by email and choose their role. Heckle roles: Admin, Tester and Viewer.</p>
      <form className="invite" onSubmit={invite} noValidate aria-label="Invite a member">
        <Field label="Email address" type="email" value={email} onChange={(e) => setEmail(e.target.value)} error={error ?? undefined} placeholder="name@company.com" autoComplete="off" />
        <SelectField label="Role" value={role} onChange={(e) => setRole(e.target.value as Role)}>
          {MOCK_ROLES.map((r) => (
            <option key={r} value={r}>
              {ROLE_LABEL[r]}
            </option>
          ))}
        </SelectField>
        <div>
          <Button type="submit" variant="primary" icon="plus">
            Send invitation
          </Button>
        </div>
      </form>
      {sent.length ? (
        <section>
          <h4>Pending invitations</h4>
          <ul>
            {sent.map((s) => (
              <li key={s}>
                {s} <Badge tone="warn">Pending</Badge>
              </li>
            ))}
          </ul>
        </section>
      ) : null}
      <section>
        <h4>Members</h4>
        <ul>
          {(members.data ?? []).map((m) => (
            <li key={m.id}>
              <b>{m.name}</b> <span className="muted">{m.email}</span> <Badge>{ROLE_LABEL[m.role]}</Badge>
            </li>
          ))}
        </ul>
      </section>
      <p className="live-note">Mock mode: invitations and role changes aren&apos;t saved. With Clerk keys this is Clerk&apos;s organisation profile.</p>
    </Drawer>
  );
}

export const InviteDialog: () => React.ReactElement | null = CLERK_KEY ? () => null : MockInvite;
