"use client";

import { Tabs } from "@heckle/ui";
import { THEME_OPTIONS, useTheme, type ThemePreference } from "@/components/theme-provider";

/** Light / Dark / System segmented control. System follows prefers-color-scheme and is the default. */
export function ThemeToggle({ className }: { className?: string }) {
  const { preference, setPreference } = useTheme();
  return (
    <Tabs
      label="Theme"
      className={className}
      items={THEME_OPTIONS}
      value={preference}
      onChange={(id) => setPreference(id as ThemePreference)}
    />
  );
}
