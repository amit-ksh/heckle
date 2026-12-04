# Task B18: The CI gate and alerts (Codex)

**Branch:** `be/B18` (from `main` at or after the commit adding this file) · **Allowed paths:** `apps/api/**`, plus `examples/github-action/**` (new) · contract changes additive only.
**Read first:** AGENTS.md, docs/tasks/B16.md (permissions, roles) and docs/tasks/B17-F14-billing.md (plans and feature gates). Both features need the Team-plan features `ci_gate` and `alerts` (`require_feature`).

## 1. Workspace API keys (needed by the CI gate)
- Table `api_keys`: id, workspace_id, name, prefix (the first 8 characters, shown in the UI), a hash of the secret (sha256 with a server pepper from the `API_KEY_PEPPER` setting; never store the plain key), created_by, created_at, last_used_at, revoked_at.
- Key format `hk_live_<32 random url-safe chars>`. It is returned **once**, at creation.
- Operations (admin only, feature `ci_gate`):
  - `POST /workspace/api-keys` → `createApiKey`
  - `GET /workspace/api-keys` → `listApiKeys` (no secrets)
  - `DELETE /workspace/api-keys/{id}` → `revokeApiKey`
- Auth: `Authorization: Bearer hk_live_...` is accepted **only** on the `/ci/*` routes. It acts as the `tester` role in the key's workspace, and the plan's features are still checked. A revoked or unknown key returns 401. Audit-log key creation and revocation.

## 2. The CI gate
- `POST /ci/checks` → `createCiCheck`. Body: `agent_id`, optional `locked_test_ids` (default: all of the agent's locked tests), optional `commit_sha`, `ref`, `repo`, `pr_number`, `budget_cents`. It re-runs the locked tests as a run (reuse the verify/run machinery and admission control, including credits), and returns `{id, status: queued, run_id, details_url}`.
- `GET /ci/checks/{id}` → `getCiCheck`: `status` (`queued`, `running`, `passed`, `failed`, `error`), the per-test results (locked test id, title, passed or regressed, the receipt headline when regressed), cost, `details_url` (the run's page in the web app, from `PUBLIC_WEB_URL`), and a `summary_markdown` suitable for a PR comment.
- `passed` means every locked test passed; any regression means `failed`; a refusal (credits, limits) or a call that couldn't connect means `error`, with the reason.
- Idempotency: the same `Idempotency-Key` header returns the same check.
- **GitHub Action** in `examples/github-action/`: `action.yml` (composite) plus a small Python or bash script. Inputs: `api-url`, `api-key`, `agent-id`, `timeout-minutes`. It creates a check, polls until it finishes, writes the summary to `$GITHUB_STEP_SUMMARY`, and exits non-zero on `failed` or `error`. Include a README with a workflow example.

## 3. Alerts
- Table `alert_channels`: workspace_id, kind (`slack` or `webhook`), name, target URL (encrypted at rest or at least never returned in full; return a masked form), events (a list), enabled, a webhook signing secret for `webhook`.
- Events: `run.failed` (a run finished with any failed call), `locked_test.regressed`, `ci_check.failed`, `credits.low` (under 10% remaining, at most once per period).
- Operations (admin only, feature `alerts`): `listAlertChannels`, `createAlertChannel`, `updateAlertChannel`, `deleteAlertChannel`, and `POST /workspace/alert-channels/{id}/test` → `testAlertChannel`.
- Delivery through an arq job: Slack incoming-webhook blocks (title, agent, the top receipt headline, a link); generic webhooks get JSON signed with `X-Heckle-Signature: t=<ts>,v1=<hmac-sha256>`. Retry with backoff up to 5 times, and record each delivery (status, response code, attempt) in `alert_deliveries`. Never block the run pipeline on delivery. Reject private, loopback and link-local target URLs (SSRF), except when `ENVIRONMENT=dev`.
- Audit-log channel changes.

## Tests
- API keys: plain key returned once, hashed at rest, revoked key 401, key rejected outside `/ci/*`, viewer/tester cannot create keys, Free and Pro plans get `feature_required`.
- CI checks: all locked tests pass → `passed`; with `simulated_agent_bug` on → `failed` with a regressed test and a receipt headline; no credits → `error` with the refusal; idempotency.
- Alerts: each event enqueues delivery to the matching channels only; Slack payload shape; webhook signature verifies; retry then give up; SSRF targets rejected; disabled channels skipped; `credits.low` once per period.
- The GitHub Action script against a stub server (pytest can run the script with a fake API).

## Done means
pytest, ruff, format and mypy green; a new Alembic migration. Leave changes uncommitted; the lead verifies and commits. Do not push. The final message lists every new endpoint, field, setting and table.
