import type { SideNavProps } from "@heckle/ui";

export const NAV_GROUPS: NonNullable<SideNavProps["groups"]> = [
  {
    label: "Test",
    items: [
      { id: "agents", label: "Agents", icon: "phone", href: "/agents" },
      { id: "gauntlets", label: "Gauntlets", icon: "grid", href: "/gauntlets" },
      { id: "hecklers", label: "Hecklers", icon: "users", href: "/hecklers" },
    ],
  },
  {
    label: "Results",
    items: [
      { id: "runs", label: "Runs", icon: "list", href: "/runs" },
      { id: "findings", label: "Findings", icon: "flag", href: "/findings" },
      { id: "locked", label: "Locked tests", icon: "lock", href: "/locked" },
      { id: "reports", label: "Report cards", icon: "report", href: "/reports" },
    ],
  },
];

export const TITLES: Record<string, string> = {
  agents: "Agents",
  gauntlets: "Gauntlets",
  hecklers: "Hecklers",
  runs: "Runs",
  findings: "Findings",
  locked: "Locked tests",
  reports: "Report cards",
  settings: "Settings",
};

/** "/runs/run_01" -> "runs" */
export function activeId(pathname: string): string {
  const seg = pathname.split("/").filter(Boolean)[0] ?? "";
  return seg in TITLES ? seg : "";
}
