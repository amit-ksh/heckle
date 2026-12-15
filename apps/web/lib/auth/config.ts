/** Build-time auth mode. NEXT_PUBLIC_* values are inlined, so these are constants per build. */
export const AMPLIFY_URL = (process.env.NEXT_PUBLIC_AMPLIFY_BACKEND_URL || "").replace(/\/$/, "");
export const AMPLIFY_KEY = process.env.NEXT_PUBLIC_AMPLIFY_BACKEND_PUBLISHABLE_KEY || "";
export const USE_MOCKS = process.env.NEXT_PUBLIC_USE_MOCKS === "true";

/** True when the Amplify Gen 3 backend is configured: real sign-in. */
export const AUTH_CONFIGURED = !!AMPLIFY_URL && !!AMPLIFY_KEY;

/** Mock mode with no Amplify backend: a fake signed-in user, no network auth. */
export const DEV_BYPASS = USE_MOCKS && !AMPLIFY_URL;

/** Cookie the bypass uses to simulate being signed out (set by "Sign out" in mock mode). */
export const MOCK_COOKIE = "heckle-mock-auth";
export const MOCK_SIGNED_OUT = "signed-out";

export const SIGN_IN_PATH = "/sign-in";
export const SIGN_UP_PATH = "/sign-up";
export const FORGOT_PATH = "/forgot-password";
export const RESET_PATH = "/reset-password";
export const HOME_PATH = "/runs";
/** Signed-in page that redeems a public heckle's sign-up token (see `?claim=` on sign-up). */
export const CLAIM_PATH = "/claim";
export const invitePath = (token: string) => `/invite/${encodeURIComponent(token)}`;

/** The backend enforces this too (`minPasswordLength` in amplify.jsonc). */
export const MIN_PASSWORD_LENGTH = 10;

/** URL prefixes behind auth (the `(app)` route group). Marketing, /r/[token], /invite/[token] and /get-heckled stay public. */
export const APP_ROUTES = ["/agents", "/gauntlets", "/hecklers", "/runs", "/findings", "/locked", "/reports", "/settings", "/claim"] as const;

export const isAppPath = (path: string) => APP_ROUTES.some((r) => path === r || path.startsWith(`${r}/`));

/** Only same-site relative redirects are honoured. */
export function safeRedirect(target: string | null | undefined): string {
  return target && target.startsWith("/") && !target.startsWith("//") ? target : HOME_PATH;
}

export const MISSING_CONFIG_MESSAGE =
  "Sign-in is not configured. Set NEXT_PUBLIC_AMPLIFY_BACKEND_URL and NEXT_PUBLIC_AMPLIFY_BACKEND_PUBLISHABLE_KEY (or AMPLIFY_BACKEND_URL and AMPLIFY_BACKEND_PUBLISHABLE_KEY at build time), or run with NEXT_PUBLIC_USE_MOCKS=true for the dev bypass.";
