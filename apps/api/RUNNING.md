# Run Heckle locally

Use Python 3.12, `uv`, Postgres at `localhost:5432` with database, user and password `heckle`, and Redis at `localhost:6379`. Run these commands from `apps/api`.

Set `ENVIRONMENT=dev` in your local `.env` before running the API, workers, or Alembic. Production settings require HTTPS, external service credentials, and PostgreSQL TLS.

```sh
uv sync
uv run alembic upgrade head
uv run python -m heckle.domain.seed
```

Set `TELEPHONY_MODE=simulated` and `LLM_PROVIDER=fake` in your local `.env` to run T1 without Twilio or an LLM account. The fake model supplies deterministic clinic scenarios and judgments. To try model-backed generation and judging, set `LLM_PROVIDER=bedrock`, `AWS_REGION`, `LLM_FAST_MODEL` and `LLM_SMART_MODEL` (Bedrock ids) and use AWS credentials from the default chain, for example `AWS_PROFILE`.

Set `AUTH_ISSUER` to the Amplify Gen 3 backend URL and use a sign-in token from it for API requests (ES256, `iss` and `aud` equal to that URL, `role` `authenticated`). Without `X-Heckle-Workspace` a request uses your personal workspace; send `X-Heckle-Workspace: <workspace id>` to use a workspace you belong to (403 otherwise). `CORS_ORIGINS` is a JSON array of web origins.

Start the API and the two workers in separate terminals.

```sh
uv run uvicorn heckle.api.main:create_app --factory --port 8000
uv run python -m heckle.workers.worker dial
uv run python -m heckle.workers.worker analysis
```

The API also serves the ConversationRelay gateway at `/relay/{call_token}`. You can run a second copy on port 8001 to host that WebSocket separately. The simulated provider invokes the gateway runtime in the dial worker's process, so simulated calls don't need a public WebSocket or phone connection.

## Plans and credits

There is no billing provider. A workspace's plan is stored on the workspace row; workspaces that never had one use `BILLING_DEFAULT_PLAN`. Upgrade one with `uv run python -m heckle.tools.set_plan --workspace wsp_... --plan free|pro|team`. Members and invites need the Team plan's `roles` feature.

Free, Pro, and Team receive 30, 300, and 1,000 credits per month. Free and plans awaiting a current billing period use UTC calendar months. `GET /workspace/usage` returns the current grant, rounded real-call debits, remaining credits, reset time, and recorded USD spend by UTC day. Simulated calls use zero credits. Live admission reserves each queued or in-flight call's maximum credits, so a request can be refused before those calls appear as debit entries. A Free workspace can authorize one real agent, and after a downgrade the oldest authorized agent keeps the slot.

## Run a simulated gauntlet

These examples use Bash or Git Bash, `curl` and `jq`.

```sh
export AUTH_TOKEN='your-sign-in-token'
api=http://localhost:8000
auth="Authorization: Bearer $AUTH_TOKEN"
post() {
  curl -fsS -H "$auth" -H 'Content-Type: application/json' -d "$2" "$api$1"
}

agent=$(post /agents '{
  "name":"T1 booking line","phone_number":"+14155550142",
  "description":"Books appointments for a synthetic clinic","simulated_agent_bug":true
}')
agent_id=$(jq -r .id <<<"$agent")
version_id=$(jq -r .latest_version.id <<<"$agent")
post "/agents/$agent_id/authorise" '{"kind":"owned","attested":true}'
check=$(post "/agents/$agent_id/test-call" '{"budget_cents":30}')
check_id=$(jq -r .id <<<"$check")
while :; do
  check=$(curl -fsS -H "$auth" "$api/agents/$agent_id/test-call/$check_id")
  answered=$(jq -r .answered <<<"$check")
  [ "$answered" != null ] && break
  sleep 1
done
printf '%s\n' "$check"

gauntlet=$(post "/agents/$agent_id/gauntlets:generate" '{"scenario_count":5}')
gauntlet_id=$(jq -r .id <<<"$gauntlet")
while :; do
  gauntlet=$(curl -fsS -H "$auth" "$api/gauntlets/$gauntlet_id")
  status=$(jq -r .generation_status <<<"$gauntlet")
  [ "$status" = ready ] && break
  [ "$status" = failed ] && { echo 'Generation failed'; exit 1; }
  sleep 1
done

selection=$(jq -c '[.scenarios[:3][].id]' <<<"$gauntlet")
target=$(jq -nc --arg version "$version_id" --arg gauntlet "$gauntlet_id" \
  --argjson scenarios "$selection" '{
    agent_version_id:$version,gauntlet_id:$gauntlet,scenario_ids:$scenarios,
    budget_cents:100,max_call_duration_ms:60000
  }')
post /runs "$target"
run=$(post /runs "$(jq -c '.confirm=true' <<<"$target")")
run_id=$(jq -r .id <<<"$run")
curl -fsSN -H "$auth" "$api/runs/$run_id/events"
call_id=$(jq -r '.calls[0].id' <<<"$run")
curl -fsS -H "$auth" "$api/calls/$call_id" | jq '{summary, turns, claims, verdicts}'
curl -fsS -H "$auth" "$api/findings" | jq
```

With `simulated_agent_bug=true`, T1 confirms the old appointment time after a correction. Set the flag to `false` for a correct read-back. In simulated mode, `+14155550143` returns no answer. The flag and number convention have no effect on Twilio. Connection checks report `answered: null` while pending, then `true` or `false` based on the provider state.

## Demo data and verification

Optionally load the synthetic design canvas into an existing workspace with `uv run python -m heckle.domain.seed --demo --workspace-id <workspace-id>`. Repeat the command safely in the same workspace.

```sh
uv run pytest -q
uv run ruff check .
uv run ruff format --check .
uv run mypy heckle
```

Tests use local Postgres and Redis, in-process HTTP and relay transports, and mocked external services. Each test gets its own Redis key prefix, including its arq queues and job IDs. Keep `REDIS_KEY_PREFIX` consistent across the API, relay, and both workers when using a custom prefix. Twilio coverage uses a mocked SDK. Simulated calls have relay-based receipts with no playable audio. Live recording ingestion, audio alignment and snippet upload are pending. The T1 simulator exercises the PoC-A booking and interruption behaviors. The gateway caps individual relay sessions at 180 seconds.

## Judge evaluation, costs and logs

Run `uv run python -m heckle.tools.judge_eval` to replay the labelled T1 transcripts offline. The report includes agreement, false Contradicted claims and a confusion table by dimension. Add `--live` to score fresh Bedrock responses using `LLM_SMART_MODEL`.

Set `LLM_PRICES_PER_MILLION` to a JSON object with `fast` and `smart` entries. Set each entry's `input` and `output` to the provider's USD price per million tokens for the configured model. Unpriced usage is recorded and logged, with zero cost for that tier. `TELEPHONY_CENTS_PER_MINUTE` sets the Twilio rate in cents per connected minute. Simulated calls accrue zero telephony minutes and cost.

`ESTIMATED_CENTS_PER_MINUTE` sets the combined cost estimate used for admission and dial reservations. Workers check settled costs and active reservations before placing each call. Budget-blocked calls are cancelled. A call already underway can cost more than its estimate.

`GET /health/ready` reports the configured LLM provider and the combined number of jobs in the dial and analysis queues. API and workers emit structured logs to stdout. Set `SENTRY_DSN` to initialize Sentry when the SDK is available. Without the SDK, startup logs that Sentry is unavailable and continues.

## Public heckles

With the API and both workers running in simulated mode, send
`POST /public/heckle-me` with a `phone_number` and an optional
`agent_description` of up to 200 characters. Omit `heckler_id` to select The
Mind-Changer. Poll `GET /public/heckles/{id}` using the returned call ID.
Completed calls return a teaser with up to three rows of validated evidence
and a `signup_token`. After sign-up, send that token in the JSON body of
`POST /public/heckles/{id}/claim` with a sign-in bearer token to retrieve the
full private report card. The first successful claim binds the report to the
signed-in workspace, which can use the same request to retrieve it again.

Public submissions allow one call per number and five per source IP per UTC
day. Status polling allows 120 requests per source IP per UTC minute. A
`429` includes `Retry-After` in seconds and the same delay in
`error.details.retry_after_seconds`.

Simulated calls can omit `verification_token`. Live calls require phone
verification before they can be queued. The future verification flow will
issue an opaque, short-lived token after a successful challenge for the
normalized number. It will store the number under
`heckle:verified-phone:<sha256(token)>` in Redis with a TTL. Intake checks that
the token matches the requested number and consumes it once when accepting
the call.

## CI checks and alerts

Apply migration `0008` with `uv run alembic upgrade head`. Set a stable,
random `API_KEY_PEPPER` on every API instance before creating CI keys.
Changing the pepper invalidates existing keys. Set `PUBLIC_WEB_URL` on the
API and workers to the web app origin used for results and alerts.

Team workspace admins can create CI keys and use the composite action in
`examples/github-action`. Existing dial and analysis workers process CI
runs. The analysis worker also delivers Slack and webhook alerts.
`ENVIRONMENT=dev` allows private alert destinations for local testing.

Webhook channels return their signing secret when created or changed from
Slack to webhook. To verify `X-Heckle-Signature`, compute HMAC-SHA256 with
that secret over the header timestamp, a dot, and the unmodified request body.
Compare the hexadecimal digest to `v1` in constant time and check timestamp
freshness. The webhook's `event`, `id`, and `workspace_id` identify the
notification across delivery attempts.
