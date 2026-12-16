"use client";

import { createPortal } from "react-dom";
import { useEffect, useId, useRef, useState } from "react";
import { Button, Field, Icon } from "@heckle/ui";
import { FormDialog } from "@/components/gauntlets/overlay";
import { ApiError } from "@/lib/api/client";
import { ROLE_LABEL } from "@/lib/auth/permissions";
import { useWorkspaces } from "@/lib/auth/use-workspaces";

/** Name a new workspace; creating it switches to it. */
function CreateWorkspaceDialog({ onClose }: { onClose: () => void }) {
  const ws = useWorkspaces();
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!name.trim()) {
      setError("Give the workspace a name.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await ws.create(name.trim());
      onClose();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't create the workspace. Try again.");
      setBusy(false);
    }
  }

  return (
    <FormDialog title="Create workspace" onClose={onClose}>
      <form className="stack" onSubmit={submit} noValidate>
        <p className="lede">A workspace holds its own agents, runs and members. You&apos;ll be its admin.</p>
        <Field label="Workspace name" name="workspace-name" placeholder="Acme Voice" value={name} onChange={(e) => setName(e.target.value)} error={error ?? undefined} autoComplete="off" />
        <div className="row">
          <Button type="submit" variant="primary" loading={busy}>
            Create workspace
          </Button>
          <Button type="button" variant="secondary" onClick={onClose}>
            Cancel
          </Button>
        </div>
      </form>
    </FormDialog>
  );
}

/** Switch between your personal workspace and the shared ones you belong to, or create one. */
export function WorkspaceSwitcher() {
  const ws = useWorkspaces();
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [creating, setCreating] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);
  const menuId = useId();

  const items = () => Array.from(menu.current?.querySelectorAll<HTMLElement>('[role^="menuitem"]') ?? []);

  useEffect(() => {
    if (open) (items().find((i) => i.getAttribute("aria-checked") === "true") ?? items()[0])?.focus();
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (!root.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", onDown);
    return () => document.removeEventListener("mousedown", onDown);
  }, [open]);

  function close(refocus = true) {
    setOpen(false);
    if (refocus) button.current?.focus();
  }

  function onKeyDown(e: React.KeyboardEvent) {
    if (!open) return;
    const list = items();
    const at = list.indexOf(document.activeElement as HTMLElement);
    const go = (i: number) => {
      e.preventDefault();
      list[(i + list.length) % list.length]?.focus();
    };
    if (e.key === "Escape") {
      e.preventDefault();
      close();
    } else if (e.key === "ArrowDown") go(at + 1);
    else if (e.key === "ArrowUp") go(at < 0 ? -1 : at - 1);
    else if (e.key === "Home") go(0);
    else if (e.key === "End") go(-1);
    else if (e.key === "Tab") close(false);
  }

  async function pick(id: string) {
    close();
    if (id === ws.current?.id) return;
    setBusy(true);
    try {
      await ws.switchTo(id);
    } finally {
      setBusy(false);
    }
  }

  return (
    // eslint-disable-next-line jsx-a11y/no-static-element-interactions -- key events bubble from the focusable menu items
    <div className="wsw" ref={root} onKeyDown={onKeyDown}>
      <button
        ref={button}
        type="button"
        className="wsw__btn"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? menuId : undefined}
        aria-label={`Workspace: ${ws.current?.name ?? "Loading"}. Switch workspace`}
        aria-busy={busy}
        onClick={() => setOpen((v) => !v)}
      >
        <span className="wsw__name">{ws.current?.name ?? "Workspace"}</span>
        <Icon name="chevron" size={14} />
      </button>
      {open ? (
        <div className="wsw__pop" id={menuId}>
          <div role="menu" aria-label="Workspaces" ref={menu} className="usermenu__list">
            {ws.options.map((o) => (
              <button key={o.id} type="button" role="menuitemradio" aria-checked={o.id === ws.current?.id} className="usermenu__item wsw__item" onClick={() => void pick(o.id)}>
                <span className="wsw__check" aria-hidden="true">
                  {o.id === ws.current?.id ? <Icon name="check" size={14} /> : null}
                </span>
                <span className="wsw__label">{o.name}</span>
                <span className="wsw__kind">{o.personal ? "Personal" : ROLE_LABEL[o.role]}</span>
              </button>
            ))}
            <button
              type="button"
              role="menuitem"
              className="usermenu__item usermenu__item--out"
              onClick={() => {
                close(false);
                setCreating(true);
              }}
            >
              <Icon name="plus" size={16} />
              Create workspace
            </button>
          </div>
        </div>
      ) : null}
      {creating ? createPortal(<CreateWorkspaceDialog onClose={() => setCreating(false)} />, document.body) : null}
    </div>
  );
}
