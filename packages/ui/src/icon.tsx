import type { IconName, IconProps } from "./types";
import { cx } from "./utils";

export const ICON_PATHS: Record<IconName, string> = {
  check: "M4.5 12.5l4.5 4.5L19.5 6.5",
  cross: "M6.5 6.5l11 11M17.5 6.5l-11 11",
  question: "M9.4 9.2a2.7 2.7 0 1 1 3.9 2.4c-.8.4-1.3 1-1.3 1.9v.4M12 17.6h.01",
  dash: "M6 12h12",
  alert: "M12 4.5l8.5 15h-17L12 4.5zM12 10.5v4M12 17.3h.01",
  play: "M8.5 5.8v12.4L18.5 12 8.5 5.8z",
  pause: "M9 5.5v13M15 5.5v13",
  phone:
    "M6 4h3.2l1.6 4.2-2.1 1.3a10.5 10.5 0 0 0 5.8 5.8l1.3-2.1L20 14.8V18a2 2 0 0 1-2 2A15.9 15.9 0 0 1 4 6a2 2 0 0 1 2-2z",
  arrow: "M5 12h14M13.5 6.5L19 12l-5.5 5.5",
  lock: "M7.5 10.5V8a4.5 4.5 0 0 1 9 0v2.5M6 10.5h12v9.5H6z",
  mic: "M12 3.5a3 3 0 0 0-3 3V12a3 3 0 0 0 6 0V6.5a3 3 0 0 0-3-3zM5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v2.5",
  grid: "M4.5 4.5h6v6h-6zM13.5 4.5h6v6h-6zM4.5 13.5h6v6h-6zM13.5 13.5h6v6h-6z",
  list: "M4.5 6.5h15M4.5 12h15M4.5 17.5h9",
  user: "M12 12a3.8 3.8 0 1 0 0-7.6 3.8 3.8 0 0 0 0 7.6zM4.5 20a7.5 7.5 0 0 1 15 0",
  users:
    "M9 11.5a3.3 3.3 0 1 0 0-6.6 3.3 3.3 0 0 0 0 6.6zM2.8 19.5a6.2 6.2 0 0 1 12.4 0M15.5 5.2a3.3 3.3 0 0 1 0 6.1M17.6 13.6a6.2 6.2 0 0 1 3.6 5.9",
  report: "M6.5 3.5h8l4 4v13h-12zM14 3.5V8h4.5M9.5 12.5h6M9.5 16h4",
  settings:
    "M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM19.2 13.5l1.3 1-1.8 3.1-1.6-.5a7 7 0 0 1-2 1.2l-.3 1.7h-3.6l-.3-1.7a7 7 0 0 1-2-1.2l-1.6.5-1.8-3.1 1.3-1a7 7 0 0 1 0-3l-1.3-1 1.8-3.1 1.6.5a7 7 0 0 1 2-1.2l.3-1.7h3.6l.3 1.7a7 7 0 0 1 2 1.2l1.6-.5 1.8 3.1-1.3 1a7 7 0 0 1 0 3z",
  wave: "M3.5 12h2M7.5 8.5v7M11.5 5v14M15.5 9v6M19.5 11v2",
  bolt: "M13 3.5L5.5 13.5H12l-1 7 7.5-10H12l1-7z",
  flag: "M5.5 20.5v-16h11l-2 4 2 4h-11",
  plus: "M12 5v14M5 12h14",
  chevron: "M9 6l6 6-6 6",
  chat: "M5 5.5h14a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1h-8l-4.5 3.5v-3.5H5a1 1 0 0 1-1-1v-9a1 1 0 0 1 1-1zM8.5 10h7M8.5 13h4",
  search: "M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM20 20l-4-4",
  share:
    "M8.6 13.5l6.8 4M15.4 6.5l-6.8 4M18 8a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5zM6 14.5A2.5 2.5 0 1 0 6 9.5a2.5 2.5 0 0 0 0 5zM18 21a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5z",
};

export const ICON_NAMES = Object.keys(ICON_PATHS) as IconName[];

export function Icon({ name, size = 16, strokeWidth = 1.75, title, className }: IconProps) {
  return (
    <svg
      className={cx("hk-icon", className)}
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={strokeWidth}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden={title ? undefined : true}
      role={title ? "img" : undefined}
    >
      {title ? <title>{title}</title> : null}
      <path d={ICON_PATHS[name] ?? ICON_PATHS.dash} />
    </svg>
  );
}
