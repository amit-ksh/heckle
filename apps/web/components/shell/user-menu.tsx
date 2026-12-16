"use client";

import Link from "next/link";
import { createPortal } from "react-dom";
import { useEffect, useId, useRef, useState } from "react";
import { Icon } from "@heckle/ui";
import { THEME_OPTIONS, useTheme } from "@/components/theme-provider";
import { useAppAuth } from "@/lib/auth/use-app-auth";
import { DEV_BYPASS } from "@/lib/auth/config";
import { useQueryClient } from "@tanstack/react-query";
import { MOCK_ROLES, getMockRole, setMockRole } from "@/lib/mocks/role";
import { ROLE_LABEL } from "@/lib/auth/permissions";
import { MOCK_PLANS, getMockPlan, setMockPlan } from "@/lib/mocks/plan";
import { PLAN_LABEL } from "@/lib/billing/plans";
import { AccountDialog } from "./account-dialog";

export const initialOf = (name: string | undefined | null): string => (name ?? "?").trim().slice(0, 1).toUpperCase() || "?";

/** Round avatar: the profile photo when there is one, else the initial. */
export function Avatar({ name, imageUrl, size = 34 }: { name: string; imageUrl?: string; size?: number }) {
  return imageUrl ? (
    // eslint-disable-next-line @next/next/no-img-element -- remote avatar, no loader configured
    <img className="usermenu__avatar" src={imageUrl} alt="" width={size} height={size} style={{ width: size, height: size }} />
  ) : (
    <span className="usermenu__avatar" aria-hidden="true" style={{ width: size, height: size, fontSize: Math.round(size * 0.41) }}>
      {initialOf(name)}
    </span>
  );
}

/** Mock mode only: act as each role to test the role-aware UI. Never rendered against a real backend. */
function RoleSwitcher() {
  const qc = useQueryClient();
  const [role, setRole] = useState(getMockRole);
  return (
    <div role="group" aria-label="Role (dev only)" className="usermenu__group">
      <span className="usermenu__grouplabel" aria-hidden="true">
        Role (dev only)
      </span>
      <div className="usermenu__roles">
        {MOCK_ROLES.map((r) => (
          <button
            key={r}
            type="button"
            role="menuitemradio"
            aria-checked={role === r}
            className="usermenu__opt"
            onClick={() => {
              setMockRole(r);
              setRole(r);
              void qc.invalidateQueries();
            }}
          >
            {ROLE_LABEL[r]}
          </button>
        ))}
      </div>
    </div>
  );
}

/** Mock mode only: report each plan to test the free, pro and team gating. Never rendered against a real backend. */
function PlanSwitcher() {
  const qc = useQueryClient();
  const [plan, setPlan] = useState(getMockPlan);
  return (
    <div role="group" aria-label="Plan (dev only)" className="usermenu__group">
      <span className="usermenu__grouplabel" aria-hidden="true">
        Plan (dev only)
      </span>
      <div className="usermenu__roles">
        {MOCK_PLANS.map((p) => (
          <button
            key={p}
            type="button"
            role="menuitemradio"
            aria-checked={plan === p}
            className="usermenu__opt"
            onClick={() => {
              setMockPlan(p);
              setPlan(p);
              void qc.invalidateQueries();
            }}
          >
            {PLAN_LABEL[p]}
          </button>
        ))}
      </div>
    </div>
  );
}

/** Account menu: who is signed in (from the session), Settings, Account (rename), theme choice and Sign out. */
export function UserMenu() {
  const { user, signOut } = useAppAuth();
  const [account, setAccount] = useState(false);
  const { preference, setPreference } = useTheme();
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);
  const menuId = useId();

  const items = () => Array.from(menu.current?.querySelectorAll<HTMLElement>('[role^="menuitem"]') ?? []);

  // Focus the first item on open.
  useEffect(() => {
    if (open) items()[0]?.focus();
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

  const name = user?.name ?? "Account";

  return (
    // eslint-disable-next-line jsx-a11y/no-static-element-interactions -- key events bubble from the focusable menu items
    <div className="usermenu" ref={root} onKeyDown={onKeyDown}>
      <button
        ref={button}
        type="button"
        className="usermenu__btn"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? menuId : undefined}
        aria-label="Account menu"
        onClick={() => setOpen((v) => !v)}
      >
        <Avatar name={name} imageUrl={user?.imageUrl} />
      </button>
      {open ? (
        <div className="usermenu__pop" id={menuId}>
          <div className="usermenu__who">
            <Avatar name={name} imageUrl={user?.imageUrl} size={40} />
            <div className="usermenu__whotext">
              <b>{name}</b>
              <span>{user?.email}</span>
            </div>
          </div>
          <div role="menu" aria-label="Account" ref={menu} className="usermenu__list">
            <Link href="/settings" role="menuitem" className="usermenu__item" onClick={() => close(false)}>
              <Icon name="settings" size={16} />
              Settings
            </Link>
            <button
              type="button"
              role="menuitem"
              className="usermenu__item"
              onClick={() => {
                close(false);
                setAccount(true);
              }}
            >
              <Icon name="user" size={16} />
              Account
            </button>
            <div role="group" aria-label="Theme" className="usermenu__group">
              <span className="usermenu__grouplabel" aria-hidden="true">
                Theme
              </span>
              <div className="usermenu__themes">
                {THEME_OPTIONS.map((o) => (
                  <button
                    key={o.id}
                    type="button"
                    role="menuitemradio"
                    aria-checked={preference === o.id}
                    className="usermenu__opt"
                    onClick={() => setPreference(o.id)}
                  >
                    {o.label}
                  </button>
                ))}
              </div>
            </div>
            {DEV_BYPASS ? <RoleSwitcher /> : null}
            {DEV_BYPASS ? <PlanSwitcher /> : null}
            <button type="button" role="menuitem" className="usermenu__item usermenu__item--out" onClick={() => void signOut()}>
              <Icon name="arrow" size={16} />
              Sign out
            </button>
          </div>
        </div>
      ) : null}
      {account ? createPortal(<AccountDialog onClose={() => setAccount(false)} />, document.body) : null}
    </div>
  );
}
