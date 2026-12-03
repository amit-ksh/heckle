"use client";

import { useState } from "react";
import type { NavLink, SideNavProps, TopNavProps } from "./types";
import { Icon } from "./icon";
import { Logo } from "./logo";
import { Button, Eyebrow } from "./primitives";
import { cx } from "./utils";

const DEFAULT_LINKS = ["Product", "Hecklers", "Receipts", "Pricing", "Docs"];

function toLink(l: string | NavLink): NavLink {
  return typeof l === "string" ? { label: l, href: `#${l.toLowerCase()}` } : l;
}

/** Top navigation. Below 768px the links and actions collapse into a built-in Menu button. */
export function TopNav({
  links = DEFAULT_LINKS,
  cta,
  ctaHref,
  loginHref,
  loginLabel = "Log in",
  animateLogo,
  linkComponent: As = "a",
  className,
}: TopNavProps) {
  const [open, setOpen] = useState(false);
  const items = links.map(toLink);
  const ctaLabel = cta || "Get heckled";
  return (
    <header className={cx("hk-topnav", className)}>
      <Logo size={26} animate={animateLogo ? "intro" : undefined} />
      <nav className="hk-topnav__links" aria-label="Main">
        {items.map((l) => (
          <As key={l.label} className="hk-link" href={l.href}>
            {l.label}
          </As>
        ))}
      </nav>
      <div className="hk-topnav__actions">
        {loginHref ? (
          <Button variant="ghost" size="s" href={loginHref} as={As}>
            {loginLabel}
          </Button>
        ) : (
          <Button variant="ghost" size="s">
            {loginLabel}
          </Button>
        )}
        {ctaHref ? (
          <Button variant="primary" size="s" arrow href={ctaHref} as={As}>
            {ctaLabel}
          </Button>
        ) : (
          <Button variant="primary" size="s" arrow>
            {ctaLabel}
          </Button>
        )}
      </div>
      <Button
        className="hk-topnav__menu-btn"
        variant="secondary"
        size="s"
        icon="list"
        aria-expanded={open}
        aria-controls="hk-topnav-menu"
        onClick={() => setOpen((v) => !v)}
      >
        Menu
      </Button>
      {open ? (
        <nav id="hk-topnav-menu" className="hk-topnav__menu" aria-label="Menu">
          {items.map((l) => (
            <As key={l.label} className="hk-link" href={l.href} onClick={() => setOpen(false)}>
              {l.label}
            </As>
          ))}
          {loginHref ? (
            <As className="hk-link" href={loginHref} onClick={() => setOpen(false)}>
              {loginLabel}
            </As>
          ) : null}
          {ctaHref ? (
            <As className="hk-link" href={ctaHref} onClick={() => setOpen(false)}>
              {ctaLabel}
            </As>
          ) : null}
        </nav>
      ) : null}
    </header>
  );
}

const DEFAULT_GROUPS: NonNullable<SideNavProps["groups"]> = [
  {
    label: "Test",
    items: [
      { id: "agents", label: "Agents", icon: "phone" },
      { id: "gauntlets", label: "Gauntlets", icon: "grid" },
      { id: "hecklers", label: "Hecklers", icon: "users" },
    ],
  },
  {
    label: "Results",
    items: [
      { id: "runs", label: "Runs", icon: "list", count: 3 },
      { id: "findings", label: "Findings", icon: "flag", count: 12 },
      { id: "locked", label: "Locked tests", icon: "lock" },
      { id: "reports", label: "Report cards", icon: "report" },
    ],
  },
];

export function SideNav({
  groups = DEFAULT_GROUPS,
  active = "runs",
  workspace = "Acme Voice",
  settingsHref,
  linkComponent: As = "a",
  onNavigate,
  footer,
  className,
}: SideNavProps) {
  return (
    <aside className={cx("hk-side", className)}>
      <Logo size={24} />
      <div className="hk-side__ws">
        <span>{workspace}</span>
        <Icon name="chevron" size={14} />
      </div>
      {groups.map((g) => (
        <nav key={g.label} className="hk-side__group" aria-label={g.label}>
          <Eyebrow>{g.label}</Eyebrow>
          {g.items.map((it) => {
            const on = it.id === active;
            const inner = (
              <>
                <Icon name={it.icon} />
                <span>{it.label}</span>
                {it.count != null ? <span className="hk-nav__count">{it.count}</span> : null}
              </>
            );
            return it.href ? (
              <As
                key={it.id}
                href={it.href}
                className={cx("hk-nav__item", on && "is-active")}
                aria-current={on ? "page" : undefined}
                onClick={() => onNavigate?.(it.id)}
              >
                {inner}
              </As>
            ) : (
              <button
                key={it.id}
                type="button"
                className={cx("hk-nav__item", on && "is-active")}
                aria-current={on ? "page" : undefined}
                onClick={() => onNavigate?.(it.id)}
              >
                {inner}
              </button>
            );
          })}
        </nav>
      ))}
      <div style={{ marginTop: "auto", display: "flex", flexDirection: "column", gap: "var(--space-3)" }}>
        {settingsHref ? (
          <As
            href={settingsHref}
            className={cx("hk-nav__item", active === "settings" && "is-active")}
            aria-current={active === "settings" ? "page" : undefined}
          >
            <Icon name="settings" />
            <span>Settings</span>
          </As>
        ) : (
          <button type="button" className={cx("hk-nav__item", active === "settings" && "is-active")}>
            <Icon name="settings" />
            <span>Settings</span>
          </button>
        )}
        {footer}
      </div>
    </aside>
  );
}
