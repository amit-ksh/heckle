# F16: Frontend on Amplify Gen 3: sign-in, workspaces, invites

Lane: frontend (`apps/web/**`, `packages/ui/**`). Depends on B22 (new endpoints in `contracts/openapi.json`). Plan: [08_AWS_Migration_Plan.md](../08_AWS_Migration_Plan.md).

Leave the tree green: `pnpm lint`, `pnpm typecheck`, `pnpm test`, `pnpm exec playwright test` (mock-mode E2E).

## 1. Remove Clerk

Remove `@clerk/nextjs`, `@clerk/testing` and every Clerk import, component, hook, appearance file and env var. `NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY` / `CLERK_SECRET_KEY` disappear from code, `.env.example` and tests.

## 2. Amplify auth client

- Add `@aws-amplifygen3/backend-client-js` (pnpm; let pnpm resolve the version).
- `next.config.ts` maps the Amplify-injected build variables to public ones: `env: { NEXT_PUBLIC_AMPLIFY_BACKEND_URL: process.env.AMPLIFY_BACKEND_URL ?? "", NEXT_PUBLIC_AMPLIFY_BACKEND_PUBLISHABLE_KEY: process.env.AMPLIFY_BACKEND_PUBLISHABLE_KEY ?? "" }`. Both are client-safe. Locally they come from `.env.local` / the repo-root `.env` (local stack: `http://localhost:<port>` and `hpk_v1.local`).
- One browser client module (`lib/auth/backend.ts`): `createClient(url, key, { auth: { sessionStore: "cookie" } })`, created lazily once. `sessionStore: "cookie"` keeps the session in a first-party `__Host-…session` cookie so middleware can see a session exists.
- Auth API (see the SDK): `backend.auth.signUp.email({ email, password, name, callbackURL })`, `backend.auth.signIn.email({ email, password })`, `backend.auth.getSession()` (`session.access_token` is the 15-minute JWT; `session.user` has `id`, `email?`, `name?`), `backend.auth.signOut()`, `backend.auth.requestPasswordReset({ email, redirectTo })`, `backend.auth.resetPassword({ token, newPassword })`, `backend.auth.updateUser({ name })`. Errors come back as `{ error }` with `error.code` (`INVALID_EMAIL_OR_PASSWORD`, `USER_ALREADY_EXISTS_USE_ANOTHER_EMAIL`, `PASSWORD_TOO_SHORT`) and `error.status` 0 when the backend is unreachable. Show friendly messages for each.
- Keep the existing auth screens' look (`components/auth/auth-screen.tsx`, design-system components only) but drive them with email + password: sign in, sign up (name, email, password), forgot password (sends the reset email; `redirectTo` = `/reset-password`), and a `/reset-password?token=` page. Drop SSO/OAuth and the `/sso-callback` route. Remove the one-time code step.
- `use-app-auth` exposes `{ isLoaded, isSignedIn, user: { id, name, email }, getToken(), signOut() }` from the Amplify session; `getToken()` returns `session.access_token` (the SDK refreshes it).
- `middleware.ts`: protected routes (`APP_ROUTES`) redirect to `/sign-in?redirect_url=…` when there is no session cookie (use `getSessionCookie(request, { baseUrl: "<url>/auth" })` from `@aws-amplifygen3/auth-js/server`, or the cookie-name check it documents). It's a UX guard; the API enforces auth. Mock mode keeps its bypass.
- The claim-a-public-heckle flow (`/claim`, `?claim=` on sign-up) keeps working with the new sign-up.

## 3. API client

- `lib/api/client.ts`: bearer = `getToken()`; add header `X-Heckle-Workspace: <id>` when a workspace is selected. The selection lives in `localStorage` (`heckle.workspace`), defaults to the personal workspace, and is cleared if `GET /workspaces` no longer lists it. Changing workspace invalidates the React Query cache.
- Regenerate types from the B22 contract: `pnpm gen:api`.

## 4. Workspaces, members, invites (B22 endpoints)

- **Workspace switcher** (`components/shell/workspace-switcher.tsx`): lists `GET /workspaces` (personal first, role shown), switches, and "Create workspace" (`POST /workspaces`, name field) which switches to the new one.
- **Invite dialog**: `POST /workspace/invites` `{ email, role }`, then shows the returned `url` with a copy button (no email is sent by Heckle). Lists pending invites (`GET /workspace/invites`) with revoke. Hidden on personal workspaces and for non-admins.
- **Settings → Members**: role select (`PATCH /workspace/members/{id}`), remove (`DELETE`), leave workspace for yourself. Surface the API's 409 "last admin" message.
- **`/invite/[token]` page**: signed out goes to sign-in/up and returns here; signed in shows `GET /invites/{token}` (workspace, role, inviter) and an Accept button (`POST /invites/{token}/accept`), then switches to that workspace and goes to `/runs`. Show clear states for email mismatch (403), expired or used (404/410).
- **User menu**: name and email from the session, "Account" (rename via `updateUser`), sign out.

## 5. Billing without Clerk

- Remove Clerk's pricing table and checkout. `/pricing` renders the three plans (Free, Pro, Team) as a static design-system table from local data, with "Current plan" for the workspace's plan (`GET /workspace` or `/workspaces`) and a "Contact us" mailto for upgrades (use a placeholder address constant, not a real one).
- `use-plan` reads the plan from the API, not Clerk claims.

## 6. Amplify Gen 3 hosting

- `apps/web/amplify.jsonc`, written by hand (the lead runs `aws amplifygen3 create`/`deploy`; don't run them):
  ```jsonc
  {
    "name": "getheckled",
    "deploy": {
      "install": "cd ../.. && pnpm install --frozen-lockfile",
      "build": "npx @aws-amplifygen3/adapter-nextjs",
      "output_directory": ".amplify"
    },
    "env": { "production": {}, "preview": {} },
    "backend": {
      "auth": {
        "appName": "Heckle",
        "emailAndPassword": { "enabled": true, "minPasswordLength": 10 },
        "trustedOrigins": ["http://localhost:5000"]
      }
    }
  }
  ```
  Keep `env.production.backend.auth` identical but **without** the localhost origin.
- A `.amplifyignore` excluding `node_modules`, `.next`, `test-results`, `playwright-report`, `e2e*`.
- Next.js must be ≥ 15.5.15 (it is 15.5.29; don't downgrade).
- **No optional catch-all routes (`[[...x]]`).** The Amplify Next.js adapter fails the build on them (`manifest generation failed: Unexpected [ at index 9: /sign-in/[[...sign-in]]`, seen on the first production deploy). Use plain `app/(auth)/sign-in/page.tsx` and `sign-up/page.tsx`. Check with `find app -name '[[*'` before finishing.
- Update `apps/web/README.md` (mock mode and live E2E sections) for Amplify auth.

## 7. Mocks and tests

- MSW handlers and fixtures: add `/workspaces`, `/workspace/invites`, `/invites/{token}` and the member routes; remove Clerk-shaped data. Mock mode (`NEXT_PUBLIC_USE_MOCKS=true`, no Amplify URL) keeps the fake signed-in user and runs every page.
- Unit tests for auth flow error mapping, workspace header and selection fallback, invite page states.
- `e2e-live/` signs up a fresh user through the Amplify auth API instead of Clerk testing tokens (`AMPLIFY_BACKEND_URL`, `AMPLIFY_BACKEND_PUBLISHABLE_KEY`, `E2E_API_URL` env).
