# Task B17 + F14: Billing (approved Dec 4: plans as drafted, refuse on overage)

**Approach:** **Clerk Billing** (built on Stripe) handles subscriptions and seats. **Heckle's own credit ledger** handles call usage.
- Clerk Billing supports flat and per-seat plans for Organizations, with the `<PricingTable />` and checkout components and `has({ plan })` / `has({ feature })` checks. Usage-based billing is "coming soon", so call usage is metered by us.
- Heckle's cost is per call: telephony minutes plus LLM tokens. Plans include a monthly allowance of **call credits** (1 credit = 1 heckled minute). The B14 cost ledger already records the real cost per call. Admission control refuses runs that would exceed the remaining credits, with a clear reason and an upgrade link.
- **Later**, when Clerk ships usage billing (or by moving to Stripe Billing meters directly), charge overage instead of refusing.
- Fees per Clerk's pricing page: Stripe 2.9% + $0.30, plus Clerk Billing 0.7%. Verify before launch.

## Plans (approved)
| Plan | Price | Seats | Credits per month | Features |
|---|---|---|---|---|
| Free | $0 | 1 | 30 min | simulated agent, 1 real agent, public report cards |
| Pro | $49 | 1 | 300 min | unlimited agents, custom hecklers, the security pack |
| Team | $99 base + $15 per seat | 3+ | 1,000 min shared | roles, the CI gate, alerts, 90-day retention |

## B17 (backend, Codex)
- `credits` ledger: monthly grant on plan renewal, debits from the B14 cost ledger per completed call (rounded up per minute), never negative. Simulated calls are free.
- Plan and features read from Clerk: Clerk session claims (`pla`, `fea`) or the Backend API, cached. Feature gates in `permissions.py` alongside the roles.
- `GET /workspace/usage` → `getWorkspaceUsage`: plan, credits granted, used and remaining, reset date, and spend per day.
- Admission control: `insufficient_credits` refusal with `details.{needed, remaining, upgrade_url}`.
- Webhook `POST /webhooks/clerk` (from B16) also handles `subscription.*` events to grant credits.

## F14 (frontend, Sonnet)
- `/pricing` (public) and Settings → Billing, using Clerk `<PricingTable for="organization">` styled with clerkAppearance.
- A usage meter in Settings and the sidebar footer (credits remaining), and the upgrade prompt on `insufficient_credits`.
- Feature-gated UI (custom hecklers, security pack, CI gate) shows "Pro" or "Team" badges and an upgrade path.

## Clerk keys (the user creates these in test mode, using Clerk's development gateway)
Plans for Organizations: `free` (the default), `pro`, `team`. Features: `custom_hecklers`, `security_pack`, `roles`, `ci_gate`, `alerts`. Pro has custom_hecklers and security_pack; Team has all five.

## User steps
In Clerk: enable Billing, connect Stripe (test mode for the hackathon), create the plans and features with the keys above.

## Also (from lead)
- Test isolation: `tests/test_core_loop.py` failed once while live workers were running against the same Redis, and passed when re-run alone. Give every test its own arq queue names and Redis key prefix so a running dev worker can never take a test job.

## F14 additions (from lead, after F13)
- **Adopt the B17 contract first:** `pnpm gen:api`, hooks and handlers for `getWorkspaceUsage`, fixtures. Handle the new refusals:
  - `insufficient_credits` (429): `details.needed`, `remaining`, `upgrade_url`
  - `feature_required` (403): `details.feature`, `required_plan`, `upgrade_url`
  - `real_agent_limit` (403): `details.limit`, `upgrade_url`
  Each one shows a clear explanation and an upgrade CTA where the action happened: new run, heckler builder, security focus, add agent.
- **Plan features:** read them from the API context, not from Clerk claims in the browser. `getWorkspace.plan` is the source of truth, because the backend applies `BILLING_DEFAULT_PLAN`.
- **Polish from F13:**
  - the truth-facts "changes to" input overflows its Frame at 1440
  - preview cost: show the real cost once the API returns it, otherwise keep the generic note
  - add a security finding and claim to the mock fixtures, so security receipts appear in mock data
- **Mock mode:** a "Plan (dev only)" switcher next to the role switcher, so free, pro and team gating can each be tested.
