"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { Button, SideNav, Tabs, type SideNavProps } from "@heckle/ui";
import { useTheme } from "@/components/theme-provider";
import { useListFindings, useListRuns } from "@/lib/api/hooks";
import { NAV_GROUPS, TITLES, activeId } from "./nav";
import { UserMenu } from "./user-menu";

const THEMES = [
  { id: "light", label: "Paper" },
  { id: "dark", label: "Stage" },
];

/** SideNav + top bar (breadcrumb, theme toggle, user menu) + content. Below 768px the nav is a drawer. */
export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const active = activeId(pathname);
  const { theme, setTheme } = useTheme();
  const [open, setOpen] = useState(false);
  const runs = useListRuns();
  const findings = useListFindings();

  useEffect(() => setOpen(false), [pathname]);

  const groups: NonNullable<SideNavProps["groups"]> = NAV_GROUPS.map((g) => ({
    ...g,
    items: g.items.map((it) => {
      const n = it.id === "runs" ? runs.data?.items.length : it.id === "findings" ? findings.data?.items.length : undefined;
      return n ? { ...it, count: n } : it;
    }),
  }));

  return (
    <div className="shell">
      <div className={`shell__nav${open ? " is-open" : ""}`}>
        <SideNav groups={groups} active={active} workspace="Personal workspace" settingsHref="/settings" linkComponent={Link} />
      </div>
      {open ? <button type="button" className="shell__scrim" aria-label="Close menu" onClick={() => setOpen(false)} /> : null}
      <div className="shell__main">
        <div className="shell__bar">
          <Button className="shell__menu" variant="secondary" size="s" icon="list" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
            Menu
          </Button>
          <p className="shell__crumb hk-mono">
            Heckle / <span>{TITLES[active] ?? "Home"}</span>
          </p>
          <div className="shell__tools">
            <Tabs label="Theme" items={THEMES} value={theme} onChange={(id) => setTheme(id === "dark" ? "dark" : "light")} />
            <UserMenu />
          </div>
        </div>
        <main className="shell__content" id="main">
          {children}
        </main>
      </div>
    </div>
  );
}
