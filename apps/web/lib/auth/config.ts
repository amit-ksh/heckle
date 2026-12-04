/** Build-time auth mode. NEXT_PUBLIC_* values are inlined, so these are constants per build. */
export const CLERK_KEY = process.env.NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY || "";
export const USE_MOCKS = process.env.NEXT_PUBLIC_USE_MOCKS === "true";

/** Mock mode with no Clerk key: a fake signed-in user, no network auth. */
export const DEV_BYPASS = USE_MOCKS && !CLERK_KEY;

/** Cookie the bypass uses to simulate being signed out (set by "Sign out" in mock mode). */
export const MOCK_COOKIE = "heckle-mock-auth";
export const MOCK_SIGNED_OUT = "signed-out";
/** The one-time code the mock sign-in flow accepts. */
export const MOCK_CODE = "424242";

export const SIGN_IN_PATH = "/sign-in";
export const SIGN_UP_PATH = "/sign-up";
export const SSO_CALLBACK_PATH = "/sso-callback";
export const HOME_PATH = "/runs";
/** Signed-in page that redeems a public heckle's sign-up token (see `?claim=` on sign-up). */
export const CLAIM_PATH = "/claim";

/** URL prefixes behind auth (the `(app)` route group). Marketing, /r/[token] and /get-heckled stay public. */
export const APP_ROUTES = ["/agents", "/gauntlets", "/hecklers", "/runs", "/findings", "/locked", "/reports", "/settings", "/claim"] as const;

export const isAppPath = (path: string) => APP_ROUTES.some((r) => path === r || path.startsWith(`${r}/`));

/** Only same-site relative redirects are honoured. */
export function safeRedirect(target: string | null | undefined): string {
  return target && target.startsWith("/") && !target.startsWith("//") ? target : HOME_PATH;
}

export const MISSING_CONFIG_MESSAGE =
  "Sign-in is not configured. Set NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY and CLERK_SECRET_KEY, or run with NEXT_PUBLIC_USE_MOCKS=true for the dev bypass.";
