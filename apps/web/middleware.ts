import { NextResponse, type NextRequest } from "next/server";
import { hasSessionCookie } from "@/lib/auth/session-cookie";
import { AMPLIFY_URL, AUTH_CONFIGURED, DEV_BYPASS, MOCK_COOKIE, MOCK_SIGNED_OUT, SIGN_IN_PATH, isAppPath } from "@/lib/auth/config";

function toSignIn(req: NextRequest) {
  const url = req.nextUrl.clone();
  url.pathname = SIGN_IN_PATH;
  url.search = `?redirect_url=${encodeURIComponent(req.nextUrl.pathname + req.nextUrl.search)}`;
  return NextResponse.redirect(url);
}

/** Dev bypass: everything is "signed in" unless the mock cookie says otherwise. */
function mockGuard(req: NextRequest) {
  if (isAppPath(req.nextUrl.pathname) && req.cookies.get(MOCK_COOKIE)?.value === MOCK_SIGNED_OUT) return toSignIn(req);
  return NextResponse.next();
}

/**
 * A UX guard only: it checks that the browser client's session cookie exists, not that it is valid
 * (see lib/auth/session-cookie.ts for why this doesn't call the SDK's getSessionCookie).
 * The API verifies the JWT on every call.
 */
function sessionGuard(req: NextRequest) {
  if (isAppPath(req.nextUrl.pathname) && !hasSessionCookie(req.cookies, AMPLIFY_URL)) return toSignIn(req);
  return NextResponse.next();
}

export default function middleware(req: NextRequest) {
  if (AUTH_CONFIGURED) return sessionGuard(req);
  if (DEV_BYPASS) return mockGuard(req);
  // No backend and no mock mode: fail closed.
  return isAppPath(req.nextUrl.pathname) ? toSignIn(req) : NextResponse.next();
}

export const config = {
  matcher: [
    // Skip Next internals and static files.
    "/((?!_next|api|[^?]*\\.(?:html?|css|js(?!on)|jpe?g|webp|png|gif|svg|ttf|woff2?|ico|csv|docx?|xlsx?|zip|webmanifest)).*)",
  ],
};
