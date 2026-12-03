# Agent rules for the Heckle repo

These rules apply to every coding agent (Codex, Claude) working here.

## Ownership — write only inside your lane
- **Backend (Codex):** `apps/api/**`, `infra/**`, `contracts/openapi.json` (generated only, never hand-edited).
- **Frontend (Claude Sonnet):** `apps/web/**`, `packages/ui/**`.
- **Lead (Claude Opus):** `docs/**`, root config, `AGENTS.md`, merges.
- Never edit another lane's files. If you need a change there, say so in your final message.
- `design-system/` is read-only reference for everyone.

## Product truths (do not violate)
- Heckle only calls phone numbers the user owns or has permission to test. Emergency, premium-rate and short-code numbers are always blocked.
- A connection failure (no answer, busy, couldn't connect, timed out) is never an agent failure.
- No verdict without a receipt. A receipt whose quote or timestamp doesn't match the transcript makes the verdict Inconclusive. This is enforced in code, not by the LLM.
- An agent's spoken claim is never proof a backend action happened: claims are Consistent / Contradicted / Unverified.
- Hecklers use synthetic identities only.
- Every query is scoped by `workspace_id`.

## Backend conventions (apps/api)
- Python 3.12, `uv`. Run: `uv run pytest`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy heckle`.
- FastAPI + Pydantic v2, SQLAlchemy 2 async, Alembic, arq on Redis.
- LLM calls only through `heckle.llm.LLMClient` (provider-agnostic). Default model `claude-opus-5-5`.
- Regenerate the contract after API changes: `uv run python -m heckle.tools.export_openapi` → `contracts/openapi.json`.
- Tests must not need the internet. Twilio and Anthropic are faked in tests.

## Frontend conventions (apps/web, packages/ui)
- Next.js 15 App Router, TypeScript strict, `pnpm`. Run: `pnpm lint`, `pnpm typecheck`, `pnpm test`, `pnpm exec playwright test`.
- Use components from `@heckle/ui` only — never redraw a design-system component. Values come from CSS variables in `tokens.css`; no raw hex in components.
- Motion: GSAP + `@gsap/react` for orchestrated animation, CSS for micro-interactions, everything skipped under `prefers-reduced-motion`.
- API calls only through the generated client in `apps/web/lib/api` (types from `contracts/openapi.json`). Mocks (MSW) until an endpoint is live.
- Accessibility: real buttons/links/labels, visible focus ring, status never by colour alone.

## General
- Small, reviewable commits. No secrets in git (`.env` is ignored; use `.env.example`).
- Leave the tree with tests, lint and types green. End with a short summary: what changed, how to run it, anything left undone.
