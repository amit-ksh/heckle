# Task B8b: Contract gaps found in F9-F10 (Codex)

**Branch:** `be/B8b` (from `main` after B8 merges) · **Allowed paths:** `apps/api/**` · additive changes only. The lead regenerates `contracts/openapi.json`.

B8 already covers `listLockedTests` and `listAgentVersions`. This task adds:

| # | Gap | Add |
|---|---|---|
| 1 | Locked state is not on findings | `FindingStatus` gains `locked`, set by `lockFinding`; `Finding.locked_test_id` |
| 2 | No connection outcome on verification | `VerificationResult` gains `connection_failed`: when the after-call ends no-answer, busy or failed. Never counted as a regression |
| 3 | `PublicHeckleRequest` is underspecified | Make `verification_token` optional for now (number verification comes later; document how it will be issued), make `heckler_id` optional (server picks the default Mind-Changer), add `agent_description` (max 200 chars) |
| 4 | No public heckle status | `GET /public/heckles/{id}` → `getPublicHeckle` returns the phase (`queued`, `dialling`, `heckling`, `judging`, `done`, `failed`) and, when done, a teaser: the top receipt with the evidence trimmed to 3 rows, plus a sign-up token that claims the full report |
| 5 | Report card is missing context | `ReportCard`: `gauntlet_name`, `hecklers_used` `[{id, name}]`, and `speaker` (`agent` or `heckler`) on each evidence row |
| 6 | Rate-limit error shape is undocumented | the 429 response in the contract: `{error:{code:"rate_limited", message, details:{retry_after_seconds}}}` plus a `Retry-After` header on public endpoints |

Keep `seed --demo` in sync.

## Tests and done means
One test per item; a connection failure on verify is never a still-failing result; public heckle status moves through its phases in simulated mode. pytest, ruff, format and mypy green. Commit on `be/B8b`, do not push. Final message lists every change.
