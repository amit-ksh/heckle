# Heckle web (apps/web)

Next.js 15 App Router, `@heckle/ui` design system, TanStack Query, generated API client in `lib/api`.

## Everyday commands

```sh
pnpm lint
pnpm typecheck
pnpm test                      # vitest (jsdom, MSW)
pnpm build && pnpm e2e         # default Playwright suite, against the mocks
```

Mock mode (no backend, no Clerk): `NEXT_PUBLIC_USE_MOCKS=true` with empty `NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY` and
`CLERK_SECRET_KEY`. The mock sign-in code is `424242`. The default suite in `e2e/` always runs in this mode.

## Live smoke suite (opt-in)

`e2e-live/` drives the whole loop in a real browser against a **real API in simulated telephony mode** and a real
Clerk dev instance. It is never part of `pnpm e2e` or CI, and refuses to start unless `LIVE_API=1`.

What it does: signs up with a Clerk test email (`...+clerk_test@example.com`, verification code `424242`), creates an
agent, passes the test call, generates a gauntlet (waiting for `generation_status: ready`), starts a run, waits for
it to finish, opens a contradicted receipt and locks it.

Setup:

1. Start the API (`apps/api`) in simulated telephony mode (see the API docs for the setting) with the same Clerk instance.
2. Put the Clerk **development** keys in the environment (`NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY`, `CLERK_SECRET_KEY`) and
   point the app at the API with `NEXT_PUBLIC_API_URL` (default `http://localhost:8000`).
3. Run it:

   ```sh
   LIVE_API=1 pnpm e2e:live          # bash
   $env:LIVE_API=1; pnpm e2e:live    # PowerShell
   ```

   The config starts `next dev` on port 3000 with mocks off unless something already answers at `LIVE_WEB_URL`.

`@clerk/testing` (`clerkSetup` in `global-setup.ts`, `setupClerkTestingToken` per test) gets past Clerk's bot
protection so headless sign-up works.

### Making the simulated agent contradict itself

A contradicted receipt needs the simulated agent to misbehave. That flag is `simulated_agent_bug`, set per agent with
`PATCH /agents/{id}` (body `{ "simulated_agent_bug": true }`). It is a dev-only field. The live test sets it right
after the test call, using the signed-in user's Clerk token.
