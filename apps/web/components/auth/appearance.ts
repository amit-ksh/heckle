import type { ClerkProvider } from "@clerk/nextjs";
import type { ComponentProps } from "react";

type Appearance = NonNullable<ComponentProps<typeof ClerkProvider>["appearance"]>;

/** Clerk's own surfaces (the UserProfile account modal) restyled from tokens.css. No raw colour values. */
export const clerkAppearance: Appearance = {
  variables: {
    colorPrimary: "var(--ink)",
    colorPrimaryForeground: "var(--paper)",
    colorBackground: "var(--paper-raised)",
    colorForeground: "var(--ink)",
    colorMutedForeground: "var(--ink-muted)",
    colorMuted: "var(--paper-sunken)",
    colorInput: "var(--paper-raised)",
    colorInputForeground: "var(--ink)",
    colorBorder: "var(--line-strong)",
    colorRing: "var(--focus)",
    colorDanger: "var(--fail)",
    fontFamily: "var(--font-sans)",
    borderRadius: "var(--radius-xs)",
  },
  elements: {
    userButtonAvatarBox: "hk-clerk-avatar",
    userButtonPopoverCard: "hk-clerk-card",
    userButtonPopoverActionButton: "hk-clerk-action",
    userButtonPopoverFooter: "hk-clerk-footer",
    modalBackdrop: "hk-clerk-backdrop",
  },
};
