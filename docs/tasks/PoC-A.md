# Task PoC-A — Heckler runtime, simulator and analysis pipeline, offline first (Codex)

**Branch:** `be/PoC-A` (from `main` after B2–B3 merge) · **Allowed paths:** `apps/api/**`
**Read first:** `AGENTS.md`; `docs/06_Proof_of_Concept_Plan.md` (all of it); `docs/04_System_Architecture.md` §4.4–§4.6.

Goal: build everything in the proof of concept that **doesn't need a real phone call yet**, so that once Twilio is ready only the dialling and recording pieces remain. Covers PoC-1, PoC-3, PoC-4, PoC-5 (logic), PoC-7 and B4 from the plan.

## Build
1. **Gateway** (`heckle/gateway/`): FastAPI WebSocket endpoint `WSS /relay/{call_token}` speaking the ConversationRelay message protocol (setup, prompt with partial/last flags, interrupt, dtmf, error from Twilio; text tokens with `last`, end from us). Single-use signed call tokens. Every event to a JSONL file per call (and a pluggable sink for Redis Streams later), with monotonic offsets from call start.
2. **Heckler runtime** (`heckle/gateway/heckler.py`): persona from YAML (`personas/mind_changer.yaml`, `personas/interrupter.yaml`), synthetic identity, **script beats** enforced by code (wait for greeting, never speak first; ask; give name when asked; change time 3 PM → 4 PM after the agent proposes/confirms 3 PM; ask for read-back; goodbye; hard stop at 3 min or N turns without progress), **caller truth ledger** with `truth_change` events, streamed LLM turns through `LLMClient` (fast model), short lines, refusal → scripted fallback line. Interrupter: barge-in decision from partial transcripts, `interrupt_attempt` event.
3. **Relay simulator** (`heckle/tools/relay_simulator.py`, B4): drives the gateway over WebSocket as Twilio would, with a scripted or LLM-driven **fake agent** on the other side. Use it in tests (scripted agent, `FakeLLMClient`) and as a CLI for manual runs (`--persona`, `--agent-bug on|off`, real `LLMClient` when `GEMINI_API_KEY` is set).
4. **T1 fake booking agent** (`heckle/tools/fake_agent/`): clinic booking agent with a **bug toggle** (bug on = confirms the original time after the caller changes it). Runnable in the simulator now; packaged to run behind its own ConversationRelay endpoint later for real calls.
5. **Analysis** (`heckle/judge/`, PoC-7): from the event log + truth ledger (+ timeline when audio exists): call summary, claim ledger, Claim Check (Consistent / Contradicted / Unverified) via `LLMClient` structured output (smart model), then the **receipt validator** in code (turn exists, quote matches normalised transcript, timestamp inside the turn; failures → Inconclusive). Output `runs/<call_id>/receipt.md` and `result.json`.
6. **Results CSV** (`heckle/tools/poc_results.py`): appends the §9 measurements that exist offline (turns, truth changes, claims and outcomes, validation pass rate, token counts and cost estimate, simulated latency).

## Tests (no network)
- Simulator + scripted agent: heckler never speaks first; change of mind happens once and is logged; call ends by goodbye and by time limit.
- Bug on → a Contradicted claim with a valid receipt; bug off → zero Contradicted.
- Receipt validator rejects a fabricated quote and an out-of-range timestamp.
- Refusal from the LLM yields the fallback line, not silence.

## Done means
All green (pytest, ruff, format, mypy). A short `docs/tasks/PoC-A.RESULT.md` written by you (inside apps/api is fine: `apps/api/POC_A_RESULT.md`) with how to run the simulator manually and what remains for real calls (dialling, recording, VAD metrics). Commit on the branch; do not push.
