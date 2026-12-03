import { ClerkProvider } from "@clerk/nextjs";
import { CLERK_KEY, DEV_BYPASS, HOME_PATH, MISSING_CONFIG_MESSAGE, SIGN_IN_PATH, SIGN_UP_PATH } from "@/lib/auth/config";
import { TokenBridge } from "./token-bridge";
import { clerkAppearance } from "./appearance";

/**
 * Wraps the signed-in app and the auth pages. Server component so ClerkProvider can read the request.
 * - Clerk key present: real Clerk.
 * - Mock mode without a key: dev bypass, children render with a fake signed-in user.
 * - Otherwise: a clear configuration error (never a silently open app).
 */
export function AuthProvider({ children }: { children: React.ReactNode }) {
  if (CLERK_KEY) {
    return (
      <ClerkProvider
        publishableKey={CLERK_KEY}
        signInUrl={SIGN_IN_PATH}
        signUpUrl={SIGN_UP_PATH}
        signInFallbackRedirectUrl={HOME_PATH}
        signUpFallbackRedirectUrl={HOME_PATH}
        appearance={clerkAppearance}
      >
        <TokenBridge />
        {children}
      </ClerkProvider>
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
