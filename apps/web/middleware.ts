import { clerkMiddleware, createRouteMatcher } from "@clerk/nextjs/server";
import { NextResponse, type NextFetchEvent, type NextRequest } from "next/server";
import { APP_ROUTES, CLERK_KEY, DEV_BYPASS, MOCK_COOKIE, MOCK_SIGNED_OUT, SIGN_IN_PATH, SIGN_UP_PATH } from "@/lib/auth/config";

const isProtected = createRouteMatcher(APP_ROUTES.map((r) => `${r}(.*)`));

const withClerk = clerkMiddleware(
  async (auth, req) => {
    if (isProtected(req)) await auth.protect();
  },
  { signInUrl: SIGN_IN_PATH, signUpUrl: SIGN_UP_PATH },
);

/** Dev bypass: everything is "signed in" unless the mock cookie says otherwise. */
function mockGuard(req: NextRequest) {
  if (isProtected(req) && req.cookies.get(MOCK_COOKIE)?.value === MOCK_SIGNED_OUT) {
    const url = req.nextUrl.clone();
    url.pathname = SIGN_IN_PATH;
    url.search = `?redirect_url=${encodeURIComponent(req.nextUrl.pathname)}`;
    return NextResponse.redirect(url);
  }
  return NextResponse.next();
}

export default function middleware(req: NextRequest, event: NextFetchEvent) {
  if (CLERK_KEY) return withClerk(req, event);
  if (DEV_BYPASS) return mockGuard(req);
  // No Clerk key and no mock mode: fail closed.
  return isProtected(req) ? NextResponse.redirect(new URL(SIGN_IN_PATH, req.url)) : NextResponse.next();
}

export const config = {
  matcher: [
    // Skip Next internals and static files, always run for API routes.
    "/((?!_next|[^?]*\\.(?:html?|css|js(?!on)|jpe?g|webp|png|gif|svg|ttf|woff2?|ico|csv|docx?|xlsx?|zip|webmanifest)).*)",
    "/(api|trpc)(.*)",
  ],
};
