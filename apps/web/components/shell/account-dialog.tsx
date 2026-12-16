"use client";

import { useState } from "react";
import { Button, Field } from "@heckle/ui";
import { FormDialog } from "@/components/gauntlets/overlay";
import { updateName } from "@/lib/auth/actions";
import { describeAuthError } from "@/lib/auth/errors";
import { useAppAuth } from "@/lib/auth/use-app-auth";

/** Account: the name shown to teammates. The email is the sign-in identity and can't be changed here. */
export function AccountDialog({ onClose }: { onClose: () => void }) {
  const { user } = useAppAuth();
  const [name, setName] = useState(user?.name ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!name.trim()) {
      setError("Enter your name.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await updateName(name.trim());
      onClose();
    } catch (err) {
      setError(err instanceof Error && err.message ? err.message : describeAuthError(err));
      setBusy(false);
    }
  }

  return (
    <FormDialog title="Account" onClose={onClose}>
      <form className="stack" onSubmit={save} noValidate>
        <Field label="Name" name="name" autoComplete="name" value={name} onChange={(e) => setName(e.target.value)} error={error ?? undefined} />
        <Field label="Email" name="email" value={user?.email ?? ""} readOnly hint="Your sign-in email can't be changed here." />
        <div className="row">
          <Button type="submit" variant="primary" loading={busy}>
            Save
          </Button>
          <Button type="button" variant="secondary" onClick={onClose}>
            Cancel
          </Button>
        </div>
      </form>
    </FormDialog>
  );
}
