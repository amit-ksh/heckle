# Task B19: Import real calls, redact personal data, retention (Codex)

**Branch:** `be/B19` (from `main` at or after the commit adding this file) · **Allowed paths:** `apps/api/**` · contract changes additive only.
**Read first:** AGENTS.md, docs/tasks/B16.md, docs/tasks/B17-F14-billing.md, and the B9 evidence worker.

## 1. Import real calls as tests
- `POST /agents/{id}/imports` → `createCallImport` (tester or admin). Input: a transcript (JSON turns `{speaker: agent|caller, text, start_ms?}`, or plain text with "Agent:" / "Caller:" lines) and optionally an audio file (multipart, wav or mp3, max 25 MB, stored privately).
- The analysis worker judges an imported call with the same Claim Check pipeline (claims, verdicts, receipts), and `evidence_timing: imported`. If audio exists, run the B9 evidence worker on it (mono audio: VAD only, no per-speaker metrics).
- `POST /imports/{id}/scenario` → `createScenarioFromImport`: the smart model drafts a scenario (heckler pick or a custom heckler draft, goal, truth facts, pass criteria) that reproduces the conversation, saved into a chosen gauntlet. This is how a production failure becomes a locked test.
- `GET /agents/{id}/imports` and `GET /imports/{id}` (`listCallImports`, `getCallImport`).
- Imports count in the cost ledger (LLM tokens) but use no call credits.

## 2. Personal-data redaction
- A redactor (regex plus a fast-model pass, configurable, `PII_REDACTION=off|regex|llm`, default `regex`) for phone numbers, emails, card numbers (Luhn), SSNs, dates of birth, street addresses, and names that the transcript gives as a person's name.
- Applied to imported transcripts **before** storage and before any LLM call, and to report-card output for every call. Store the redaction map only if `PII_KEEP_ORIGINAL=true` (default false).
- Workspace setting `redact_report_cards` (default true, admin only, through `updateWorkspace` if it exists, otherwise add `PATCH /workspace` → `updateWorkspace`).
- Truth facts that the heckler itself spoke (synthetic data) are not redacted on the private call view, so receipts still make sense; report cards redact them as well.
- Security receipts (`pii_disclosure`) show the leaked value masked (`•••• 4321`) everywhere except to admins in the private view.

## 3. Retention
- By plan: Free 7 days, Pro 30 days, Team 90 days (settings, overridable per workspace downwards only).
- A daily arq cron job deletes recordings, snippets and imported audio from storage, and clears transcript text (keeping verdicts, claims' categories, metrics and costs as aggregates) for calls older than the retention period. Locked tests keep the receipts they need (their evidence turns and snippets) until the locked test is deleted.
- Report cards older than retention keep working with redacted text and no audio.
- `GET /workspace` gains `retention_days`; calls past retention show `purged_at`.
- Audit-log each purge run (counts only).

## Tests
- Transcript parsing in both formats; import → judged with receipts; scenario drafted from an import; credits untouched.
- Redaction: each PII class, Luhn, no false positive on order numbers and times, applied before the LLM (assert on the fake LLM's input), report cards redacted, admins see unmasked security values.
- Retention: purges old artefacts per plan, keeps locked-test evidence, idempotent, report cards still render.

## Done means
pytest, ruff, format and mypy green; a new Alembic migration. Leave changes uncommitted; the lead verifies and commits. Do not push. The final message lists every new endpoint, field and setting.
