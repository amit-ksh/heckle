import { AUTH_CONFIGURED, DEV_BYPASS, MISSING_CONFIG_MESSAGE } from "@/lib/auth/config";
import { TokenBridge } from "./token-bridge";

/**
 * Wraps the signed-in app and the auth pages.
 * - Amplify backend configured: real sign-in; the token bridge gives the API client the session JWT.
 * - Mock mode without a backend: dev bypass, children render with a fake signed-in user.
 * - Otherwise: a clear configuration error (never a silently open app).
 */
export function AuthProvider({ children }: { children: React.ReactNode }) {
  if (AUTH_CONFIGURED) {
    return (
      <>
        <TokenBridge />
        {children}
      </>
    );
  }
  if (DEV_BYPASS) return <>{children}</>;
  return (
    <main className="page" role="alert">
      <h1 className="page__title">Sign-in is not configured</h1>
      <p className="page__lede">{MISSING_CONFIG_MESSAGE}</p>
    </main>
  );
}
