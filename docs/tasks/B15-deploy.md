# Task B15: Deploy-ready (Codex)

**Branch:** `be/B15` (from `main` at or after the commit adding this file) · **Allowed paths:** `apps/api/**`, `infra/**`, `render.yaml` (new, repo root), `.github/workflows/**` (new) · no contract changes.
**Read first:** AGENTS.md; docs/07_Implementation_Plan.md (B15 row: Render, Neon, R2); `infra/docker-compose.yml`; `apps/api/README.md`.
**Hosting (from the plan):** Render (API web service, dial worker, analysis worker, Redis), Neon Postgres, Cloudflare R2. The web app is deployed separately (Vercel or Render static); include it in `render.yaml` as a Node web service only if trivial. **Do not deploy anything**: there are no accounts or credentials yet. Make it a one-click deploy once they exist.

## Deliverables
- `apps/api/Dockerfile`: multi-stage, `uv` lockfile install, non-root user, ffmpeg installed (the evidence worker), one image for the API and both workers (the command chooses the role). A `.dockerignore`.
- Entrypoint roles: `api` (uvicorn with `--proxy-headers`, `PORT` from the environment), `worker-dial`, `worker-analysis`, `migrate` (alembic upgrade head). Migrations run as a Render pre-deploy command, never on every boot of a worker.
- `render.yaml` blueprint: the three services from the one image, a Redis (Key Value) instance, env var groups with `sync: false` for secrets, health check `/health/ready`, and the right plans noted in comments (free/starter).
- **Production settings validation:** when `ENVIRONMENT=production`, refuse to start if required secrets are missing or insecure (Clerk keys, `API_KEY_PEPPER`, `PUBLIC_BASE_URL` not https, `CORS_ORIGINS` containing localhost, `telephony_mode=twilio` without Twilio creds, R2 missing), with one clear error listing every problem. Neon: accept `postgres://` and `postgresql://` URLs and require `sslmode`; tune the async pool for Neon's pooler (`pool_pre_ping`, small pool, no prepared-statement cache when using pgbouncer).
- `infra/docker-compose.prod.yml`: the full stack locally from the production image (api, two workers, postgres, redis) for a pre-flight check.
- **Smoke test:** `uv run python -m heckle.tools.smoke --base-url <url> [--token <clerk jwt or hk_live key>]` checks `/health/ready`, the OpenAPI document, CORS preflight, an authenticated `getWorkspace` when a token is given, and the Twilio callback route rejecting an unsigned request (403). Exit codes for CI.
- `.github/workflows/api.yml`: ruff, format check, mypy and pytest with Postgres and Redis services, on pushes and PRs touching `apps/api/**`; plus a Docker build job (no push).
- `docs/DEPLOY.md` (allowed for this task): step-by-step for Neon, R2 (bucket, CORS for signed audio), Render blueprint, Clerk production instance, Twilio webhook URLs, and the smoke test.

## Verification Codex must do
- `docker build` the image if Docker is available in the sandbox; otherwise say so and lint the Dockerfile with hadolint if present.
- Tests for the production settings validation (each problem listed), the Neon URL normalisation, the entrypoint roles parsing, and the smoke tool against the test app (in-process) including the failing paths.

## Done means
pytest, ruff, format and mypy green. Leave changes uncommitted; the lead verifies (including a local `docker compose -f infra/docker-compose.prod.yml up` run) and commits. Do not push. The final message lists every file and the exact account steps for the user.
