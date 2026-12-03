import type { SideNavProps, TopNavProps } from "./types";
import { Icon } from "./icon";
import { Logo } from "./logo";
import { Button, Eyebrow } from "./primitives";
import { cx } from "./utils";

const DEFAULT_LINKS = ["Product", "Hecklers", "Receipts", "Pricing", "Docs"];

export function TopNav({ links = DEFAULT_LINKS, cta, animateLogo, className }: TopNavProps) {
  return (
    <header className={cx("hk-topnav", className)}>
      <Logo size={26} animate={animateLogo ? "intro" : undefined} />
      <nav className="hk-topnav__links" aria-label="Main">
        {links.map((l) => (
          <a key={l} className="hk-link" href={`#${l.toLowerCase()}`}>
            {l}
          </a>
        ))}
      </nav>
      <div className="hk-topnav__actions">
        <Button variant="ghost" size="s">
          Log in
        </Button>
        <Button variant="primary" size="s" arrow>
          {cta || "Get heckled"}
        </Button>
      </div>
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

export function SideNav({ groups = DEFAULT_GROUPS, active = "runs", workspace = "Acme Voice", className }: SideNavProps) {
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
          {g.items.map((it) => (
            <button
              key={it.id}
              type="button"
              className={cx("hk-nav__item", it.id === active && "is-active")}
              aria-current={it.id === active ? "page" : undefined}
            >
              <Icon name={it.icon} />
              <span>{it.label}</span>
              {it.count != null ? <span className="hk-nav__count">{it.count}</span> : null}
            </button>
          ))}
        </nav>
      ))}
      <div style={{ marginTop: "auto" }}>
        <button type="button" className="hk-nav__item">
          <Icon name="settings" />
          <span>Settings</span>
        </button>
      </div>
    </aside>
  );
}
