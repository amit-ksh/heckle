"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";

/** What is on screen. */
export type Theme = "light" | "dark";
/** What the person chose. "system" follows the OS and is the default. */
export type ThemePreference = Theme | "system";
export const THEME_KEY = "heckle-theme";

export const THEME_OPTIONS: { id: ThemePreference; label: string }[] = [
  { id: "light", label: "Light" },
  { id: "dark", label: "Dark" },
  { id: "system", label: "System" },
];

/**
 * Inline script run before hydration: persisted Light or Dark, else the OS preference (System).
 * Keeps `<html data-theme>` correct on first paint.
 */
export const THEME_INIT_SCRIPT = `(function(){try{var t=localStorage.getItem("${THEME_KEY}");if(t!=="light"&&t!=="dark"){t=window.matchMedia&&window.matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light"}document.documentElement.setAttribute("data-theme",t)}catch(e){}})();`;

interface ThemeCtx {
  /** The theme actually applied. */
  theme: Theme;
  /** The choice behind it: Light, Dark or System. */
  preference: ThemePreference;
  setPreference: (p: ThemePreference) => void;
  /** Sets an explicit theme. */
  setTheme: (t: Theme) => void;
}

const Ctx = createContext<ThemeCtx>({ theme: "light", preference: "system", setPreference: () => {}, setTheme: () => {} });

const systemTheme = (): Theme => (typeof window !== "undefined" && window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light");

function readPreference(): ThemePreference {
  try {
    const t = localStorage.getItem(THEME_KEY);
    return t === "light" || t === "dark" ? t : "system";
  } catch {
    return "system";
  }
}

export function ThemeProvider({ children }: { children: React.ReactNode }) {
  const [preference, setPreferenceState] = useState<ThemePreference>("system");
  const [theme, setThemeState] = useState<Theme>("light");

  const apply = useCallback((t: Theme) => {
    setThemeState(t);
    document.documentElement.setAttribute("data-theme", t);
  }, []);

  useEffect(() => {
    const p = readPreference();
    setPreferenceState(p);
    const attr = document.documentElement.getAttribute("data-theme");
    setThemeState(attr === "dark" || attr === "light" ? attr : p === "system" ? systemTheme() : p);
  }, []);

  // While on System, follow the OS when it changes.
  useEffect(() => {
    if (preference !== "system" || !window.matchMedia) return;
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    const on = () => apply(mq.matches ? "dark" : "light");
    mq.addEventListener?.("change", on);
    return () => mq.removeEventListener?.("change", on);
  }, [preference, apply]);

  const setPreference = useCallback(
    (p: ThemePreference) => {
      setPreferenceState(p);
      apply(p === "system" ? systemTheme() : p);
      try {
        if (p === "system") localStorage.removeItem(THEME_KEY);
        else localStorage.setItem(THEME_KEY, p);
      } catch {
        /* storage unavailable: the choice lasts for this page view */
      }
    },
    [apply],
  );

  const value = useMemo(() => ({ theme, preference, setPreference, setTheme: (t: Theme) => setPreference(t) }), [theme, preference, setPreference]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useTheme(): ThemeCtx {
  return useContext(Ctx);
}
