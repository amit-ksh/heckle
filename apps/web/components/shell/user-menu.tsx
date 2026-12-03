"use client";

import { UserButton } from "@clerk/nextjs";
import { useEffect, useRef, useState } from "react";
import { Icon } from "@heckle/ui";
import { CLERK_KEY } from "@/lib/auth/config";
import { useAppAuth } from "@/lib/auth/use-app-auth";

function MockUserMenu() {
  const { user, signOut } = useAppAuth();
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent | KeyboardEvent) => {
      if (e instanceof KeyboardEvent ? e.key === "Escape" : !root.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", close);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", close);
    };
  }, [open]);

  return (
    <div className="usermenu" ref={root}>
      <button type="button" className="usermenu__btn" aria-haspopup="menu" aria-expanded={open} aria-label="Account menu" onClick={() => setOpen((v) => !v)}>
        <span className="usermenu__avatar" aria-hidden="true">
          {(user?.name ?? "?").slice(0, 1).toUpperCase()}
        </span>
      </button>
      {open ? (
        <div className="usermenu__pop" role="menu">
          <div className="usermenu__who">
            <b>{user?.name}</b>
            <span>{user?.email}</span>
          </div>
          <button type="button" role="menuitem" className="usermenu__item" onClick={() => void signOut()}>
            <Icon name="arrow" size={16} />
            Sign out
          </button>
        </div>
      ) : null}
    </div>
  );
}

/** Clerk's UserButton (restyled via the provider's `appearance`), or the mock menu in the dev bypass. */
export function UserMenu() {
  return CLERK_KEY ? <UserButton /> : <MockUserMenu />;
}
