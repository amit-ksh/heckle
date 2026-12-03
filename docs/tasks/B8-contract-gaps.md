# Task B8 — Contract gaps found by the frontend (Codex)

**Branch:** `be/B8` (from `main` after B5–B7 merge) · **Allowed paths:** `apps/api/**`
All changes **additive** to the contract (new endpoints and new optional/added fields; nothing removed or renamed). The lead regenerates `contracts/openapi.json` after merge.

Found while building F5–F8 (screens currently derive or fake these):

| # | Gap | Add |
|---|---|---|
| 1 | No gauntlets list | `GET /gauntlets?agent_id=` → `listGauntlets` (paged) |
| 2 | No agent versions list | `GET /agents/{id}/versions` → `listAgentVersions` |
| 3 | No locked tests list | `GET /locked-tests?agent_id=` → `listLockedTests` (with latest verification result) |
| 4 | No "regenerate one scenario" | `POST /scenarios/{id}/regenerate` → `regenerateScenario` (arq job; returns the updated scenario when done, or a job handle) |
| 5 | Run summaries lack aggregates | `RunSummary` + `RunDetail`: `agent_id`, `pass_rate` (judged calls only, connection outcomes excluded), `contradicted_count`, `verdict_counts`, `fixes_verified_count`, `latency_p50_ms`, `latency_p95_ms` |
| 6 | Agent list lacks last outcome | `Agent`: `last_run` `{id, status, pass_rate, started_at}` |
| 7 | Call metrics lack p95 | `CallMetrics.latency_p95_ms` (and agent vs heckler latency separately) |
| 8 | No call audio URL | `CallDetail.audio` `{url, expires_at, channels: ["agent","heckler"]}`: a signed URL when a recording exists, `null` for simulated calls |
| 9 | Finding lacks run link | `Finding.run_id` and `Finding.call_id` |
| 10 | No repeat count | `RunCreate.repeat` (1–5, default 1): each scenario dialled N times; estimate scales |
| 11 | Fixes-verified count | `GET /workspace/stats?range=7d` → `getWorkspaceStats` (`fixes_verified`, runs, calls, contradicted) for the dashboard tile |

Also: `useGetCall` polling is client-side; no change needed. Keep fixtures (`seed --demo`) in sync with every new field.

## Tests
One test per new endpoint/field; aggregate maths (pass rate excludes no-answer; p95 on a known distribution); repeat count multiplies calls and estimate.

## Done means
pytest, ruff, format, mypy green; commit on `be/B8`; do not push. Final message lists every new endpoint and field.
