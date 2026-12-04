# Task B20: Fixes from the Dec 5 live run (Codex)

**Branch:** `be/B20` (from `main`) · **Allowed paths:** `apps/api/**` · contract changes additive only.

## 1. Gauntlet generation fails on live Gemini (blocker)
`POST /agents/{id}/gauntlets:generate` ends in `generation_status: failed` with 0 scenarios. Analysis-worker log:
```
google.genai.errors.ClientError: 400 INVALID_ARGUMENT ... 'The specified schema produces a constraint that has too many states for serving. Typical causes ... long enum names, long array length limits (especially when nested), integers or numbers with minimum/maximum bounds or strings with complex formats'
  at heckle/workers/generation.py line 185 (sdk.models.generate_content)
```
Since B16 the generation response schema includes dials (0–10 bounds), truth facts, categories and so on.
- Send Gemini a **simplified response schema** (no numeric min/max, no maxItems on nested arrays, no long enums or patterns, minimal nesting), then **validate and clamp with the full Pydantic model on our side** (clamp dials to 0–10, truncate lists, map unknown enums to defaults; reject only what can't be repaired). Do this centrally in the Gemini `LLMClient` (derive a "serving schema" from any Pydantic model) so the judge, the heckler preview, the import-scenario draft and generation all benefit.
- If Gemini still returns 400 for the schema, retry once without the response schema (JSON mode plus the schema in the prompt) and validate.
- A test that builds the serving schema for every structured-output model used in the code and asserts it has no `minimum`, `maximum`, `maxItems`, `pattern` or `format` keys and a bounded nesting depth.
- `tools/judge_eval --live` and a new `uv run python -m heckle.tools.live_llm_check` (generation, preview, judge and import draft, one call each, against the configured provider; skips with a message when there's no key). Do not run live checks in pytest.

## 2. Failed jobs lose their reason
The same job then logged `error serializing result ... TypeError: can't pickle multidict._multidict.CIMultiDictProxy objects`: arq tried to pickle the raised SDK exception.
- Workers must catch provider exceptions and re-raise or store a plain, picklable error (message, provider status code), never the SDK object.
- Store the failure reason on the gauntlet (`generation_error`: a short user-safe message, additive in the contract) and log the full detail. The same for other job types that end in a failed status.

## Done means
pytest, ruff, format and mypy green. Leave uncommitted; the lead verifies against live Gemini and commits.
