/**
 * Edge-safe "is there a session cookie?" check for middleware.
 *
 * The browser client (`sessionStore: "cookie"`) keeps its session in a first-party cookie named
 * `__Host-<storageKey>.session` (no prefix over plain http outside localhost), chunked as `.0`, `.1`...
 * when long. `<storageKey>` is `backend-<first label of the backend host>-auth-token`, the default
 * `createClient` derives. This mirrors `getSessionCookie` from `@aws-amplifygen3/auth-js/server`, which
 * cannot be bundled for the edge runtime because that module imports the AWS credential chain.
 * It is an existence check only: the API verifies the JWT on every call.
 */
export function sessionCookieNames(backendUrl: string): string[] {
  const keys = ["backend-auth-token"];
  try {
    keys.unshift(`backend-${new URL(backendUrl).hostname.split(".")[0]}-auth-token`);
  } catch {
    // a malformed URL leaves only the bare key
  }
  return keys.flatMap((k) => [`__Host-${k}.session`, `${k}.session`]);
}

export function hasSessionCookie(cookies: { has(name: string): boolean }, backendUrl: string): boolean {
  return sessionCookieNames(backendUrl).some((n) => cookies.has(n) || cookies.has(`${n}.0`));
}
