# B22: Backend on AWS: Bedrock, S3, Amplify auth, own workspaces

Lane: backend (`apps/api/**`, `contracts/openapi.json` generated). Plan: [08_AWS_Migration_Plan.md](../08_AWS_Migration_Plan.md).

Leave the tree green: `uv run pytest`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy heckle`. Tests stay offline: fake Bedrock with a stub boto3 client, fake JWKS with a locally generated ES256 key.

## 1. LLM: Bedrock replaces Gemini and Anthropic

- New `heckle/llm/bedrock.py`, `BedrockLLMClient`, implementing `LLMClient` with boto3 `bedrock-runtime` **Converse** / **ConverseStream** (provider-agnostic API: no model-specific request bodies).
  - boto3 is synchronous: run `converse` in `asyncio.to_thread`. For `stream`, iterate the EventStream in a worker thread and hand text deltas to the coroutine through an `asyncio.Queue`, so the event loop never blocks and the first delta is yielded as soon as it arrives (live phone turns depend on time to first token).
  - `complete` and `structured` use `LLM_SMART_MODEL`, `stream` uses `LLM_FAST_MODEL` (same split as today). System prompt goes in `system=[{"text": ...}]` only when non-empty.
  - `structured`: force a tool (`toolChoice: {"tool": {"name": ...}}`) whose `inputSchema.json` is `serving_schema(schema.model_json_schema())`. Validate the tool input with the Pydantic model, then `repair_output` like the Gemini client does. If the model returns no tool call or the request is rejected as a schema problem (`ValidationException`), retry once with the schema in the prompt and parse JSON from the text (strip code fences). Still invalid gives `LLMRefusal("invalid_output")`.
  - Ignore `reasoningContent` blocks; only `text` (and `toolUse`) count. Empty text gives `LLMRefusal("empty_response")`. `stopReason` `content_filtered` or `guardrail_intervened` gives `LLMRefusal("safety_block")`.
  - Usage: `usage.inputTokens` / `outputTokens` (stream: the `metadata` event) into `llm_request("bedrock", model, lane)`.
  - Client config: `region_name=settings.aws_region`, `botocore.config.Config(read_timeout=llm_timeout_seconds, retries={"max_attempts": 3, "mode": "standard"})`. Create the client once per `BedrockLLMClient` (boto3 clients are thread-safe). Credentials come from the default chain (ECS task role in AWS, `AWS_PROFILE` locally).
- Settings: `llm_provider: Literal["bedrock", "fake"] = "bedrock"`; `aws_region: str = "ap-southeast-2"` (env `AWS_REGION`); `llm_fast_model` and `llm_smart_model` default to `""` (no model id in code). Production requires both when provider is `bedrock`.
- Delete `heckle/llm/gemini.py`, `heckle/llm/anthropic.py`, the `gemini_api_key` / `anthropic_api_key` settings, and the `google-genai` and `anthropic` dependencies (update `uv.lock`). Rewrite `heckle/tools/list_models.py` to list Bedrock text models and inference profiles in `AWS_REGION`, or delete it if nothing uses it. Fix every other reference (`api/main.py`, `workers/worker.py`, `tools/relay_simulator.py`, `tools/__init__.py`, tests).

## 2. Storage: S3 replaces R2

- Settings: `recordings_bucket: str = ""` (env `RECORDINGS_BUCKET`). Remove `r2_*`.
- `recording_client` returns `boto3.client("s3", region_name=settings.aws_region, config=Config(signature_version="s3v4"))` when a bucket is set (credentials from the default chain), else `None` (dev-only local files, unchanged).
- Playback keeps the 5-minute presigned GET. Error messages and docstrings say S3, not R2.

## 3. Auth: Amplify Gen 3 JWT replaces Clerk

- Settings: `auth_issuer: str = ""` (env `AUTH_ISSUER`, the Amplify backend URL, e.g. `https://xxxx.amplifygen3...`), `auth_clock_skew_seconds: int = 5`. Remove every `clerk_*` setting.
- Replace `ClerkVerifier` with `AmplifyAuthVerifier` (keep the JWKS caching, lock and 10-second retry back-off): JWKS URL `{auth_issuer.rstrip('/')}/auth/jwks`, keys with `kty` EC, `crv` P-256, `alg` ES256. Decode with `algorithms=["ES256"]`, `issuer=audience=auth_issuer`, require `iss`, `aud`, `exp`, `iat`, `sub`. Reject unless `role == "authenticated"`. Token claims available: `sub`, `email`, `email_verified`, `name`, `role`, `sid`.
- Workspace selection: optional request header **`X-Heckle-Workspace: <workspace id>`**. Absent gives the caller's personal workspace, provisioned on first use (scope key `personal:<sub>`, caller `admin`, plus the default project as today). Present gives that workspace if the caller is an active member, else 403 `forbidden`.
- Member name and email come from the token (`name`, `email`) and are refreshed when they change.
- Role comes only from the `members` row (`admin`, `tester`, `viewer`). There are no org claims any more.
- `HTTPBearer` scheme name `AmplifyBearer`. Error messages say "sign-in token", not Clerk. Workspace API keys (`hk_live_`) are unchanged.

## 4. Workspaces, members and invites (new API)

All scoped and permission-checked like the existing routes. Add Pydantic schemas in the API schema module and regenerate the contract.

| Method | Path | Who | Does |
|---|---|---|---|
| GET | `/workspaces` | any signed-in user | List the caller's active memberships: `id`, `name`, `role`, `personal` (bool), `plan`. Always includes the personal workspace (provision it if missing). |
| POST | `/workspaces` | any signed-in user | `{name}` (1–80 chars). Creates a team workspace with its default project; caller becomes `admin`. Returns the workspace. |
| PATCH | `/workspace` | admin | Rename (`{name}`); personal workspaces can be renamed too. |
| GET | `/workspace/members` | viewer+ | Existing; keep shape. |
| PATCH | `/workspace/members/{id}` | admin | `{role}`. Never leave a workspace without an admin (409 `conflict`). |
| DELETE | `/workspace/members/{id}` | admin, or the member themselves | Marks removed. Same last-admin rule. The personal workspace owner can't be removed. |
| GET | `/workspace/invites` | admin | Pending (not accepted, not revoked, not expired) invites. |
| POST | `/workspace/invites` | admin | `{email, role}`. Not allowed on a personal workspace (409). Creates an invite valid 7 days and returns it **with** `token` and `url` (`{PUBLIC_WEB_URL}/invite/{token}`). Only a SHA-256 hash of the token is stored. Re-inviting the same pending email replaces the old invite. |
| DELETE | `/workspace/invites/{id}` | admin | Revoke. |
| GET | `/invites/{token}` | signed-in | Preview: workspace name, role, inviter name, expiry, and whether the caller's email matches. |
| POST | `/invites/{token}/accept` | signed-in | Caller's token `email` must equal the invite email (case-insensitive), else 403. Adds or reactivates the member with the invite role. Returns the workspace. Single use. |

Audit-log member and invite changes (`member.role_changed`, `member.removed`, `invite.created`, `invite.revoked`, `invite.accepted`) with the actor's member id.

## 5. Billing without Clerk

- Remove `/webhooks/clerk`, svix signature verification, `sync_subscription`, `MembershipEvent`, the `pla`/`fea` claim handling and `billing_claims` if nothing else uses it.
- Entitlements come from the workspace row: `workspace_entitlements` with `billing_default_plan` for workspaces that never had a plan set. Keep credit grants; their timestamp column is renamed (below).
- Add `uv run python -m heckle.tools.set_plan --workspace <id> --plan free|pro|team` (writes the plan and features, audit-logged) so an operator can upgrade a workspace without a billing provider.

## 6. Migration 0013

Alembic revision after 0012:

- `workspaces.clerk_org_id` → `scope_key` (keep unique, nullable for team workspaces created through the API, which get `NULL`), and back-fill nothing else.
- `members.clerk_user_id` → `user_id` (keep the `(workspace_id, user_id)` unique constraint, renamed). Drop `members.clerk_event_at`.
- `credit_grants.clerk_event_at` → `event_at`.
- Workspace column `personal boolean not null default false` (true for `personal:` scope keys, back-filled).
- New `workspace_invites`: `id` (same id style as other tables), `workspace_id` FK, `email` (lower-cased), `role`, `token_hash` unique, `invited_by` (member id), `expires_at`, `accepted_at`, `accepted_by`, `revoked_at`, `created_at`; index on `(workspace_id, email)`.
- Downgrade reverses it.

## 7. Database URL from Secrets Manager, migrations on start

- If `DATABASE_URL` is not set but `DB_SECRET` is (the JSON of an RDS-generated secret: `username`, `password`, `host`, `port`, `dbname`), build `postgresql+asyncpg://user:pass@host:port/dbname?sslmode=require` (URL-encode user and password). Same for `MIGRATION_DATABASE_URL` defaulting to the same URL.
- Remove the Neon special cases from `core/database.py` and config (`is_neon`). Plain `sslmode` handling stays.
- `heckle.tools.entrypoint api`: when `MIGRATE_ON_START=true`, run `alembic upgrade head` first, holding a Postgres advisory lock (`pg_advisory_lock`) so parallel tasks don't race, then start uvicorn.

## 8. Production settings check

`production_problems` now requires: `AUTH_ISSUER` public HTTPS; `PUBLIC_BASE_URL` public HTTPS; `CORS_ORIGINS` public HTTPS origins; `RECORDINGS_BUCKET`; `API_KEY_PEPPER` ≥ 32 bytes; `LLM_FAST_MODEL` and `LLM_SMART_MODEL` when provider is `bedrock`; Twilio values, `RELAY_TOKEN_SECRET` and `GATEWAY_PUBLIC_WSS` only when `TELEPHONY_MODE=twilio`.

## 9. Housekeeping

- Update `apps/api/README.md`, `.env.example` files inside `apps/api` if any, and `heckle/tools/smoke.py` (no Clerk webhook check; add `GET /workspaces` with a token).
- `infra/docker-compose*.yml` stay usable for local dev (Postgres, Redis); drop R2/Clerk/Gemini env from them.
- Regenerate `contracts/openapi.json`.
- Do **not** touch `apps/web`, `render.yaml`, root files or `docs/` other than this task's notes in your final message.
