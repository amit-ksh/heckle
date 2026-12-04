# Task B9: Real calls through Twilio, finished and evidence-backed (Codex)

**Branch:** `be/B9` (from `main` at or after the commit adding this file) · **Allowed paths:** `apps/api/**` · contract changes additive only.
**Read first:** AGENTS.md; architecture §4 (calls) and §5 (evidence) in docs/04_System_Architecture.md; PoC plan §7 (E3, E4, E6) in docs/06_Proof_of_Concept_Plan.md; the existing code in `telephony/provider.py`, `gateway/relay.py`, `workers/recordings.py`, `api/integrations.py`, `api/evidence.py`, `api/call_data.py`.
**Context:** simulated telephony is complete and verified live. `TwilioTelephony`, the Twilio callbacks and `store_recording` exist but have never run against Twilio. The user is still setting up the Twilio account, so **everything here must be testable offline** with mocked Twilio HTTP and fixture audio, plus a live smoke tool that runs once credentials exist.

## 1. Twilio call path, hardened
- `place_call`: ConversationRelay TwiML pointing at `GATEWAY_PUBLIC_WSS`, dual-channel recording (`record=record-from-answer-dual`), `statusCallback` and `recordingStatusCallback` on `PUBLIC_BASE_URL`, machine detection (`machineDetection=DetectMessageEnd` or `Enable`, configurable), a time limit from the scenario budget, and the heckler's `voice`.
- Callbacks: every Twilio webhook verifies `X-Twilio-Signature` (behind proxies: reconstruct the URL from `PUBLIC_BASE_URL`), is **idempotent** (dedupe by `CallSid` + `CallStatus` / `RecordingSid`; a repeat returns 200 with no change), and tolerates out-of-order arrival.
- Status mapping to Heckle's call statuses: busy, no-answer, failed, canceled, completed; answering machine → `voicemail` (or the existing closest status), with no judging and **no credit charge**. Canceled-by-us (budget stop, run cancel) hangs up through the API.
- Use real `CallDuration`/`RecordingDuration` for the telephony part of the B14 cost ledger and B17 credits (per started minute), priced by a `TELEPHONY_PRICE_PER_MINUTE_CENTS` setting.
- The gateway: confirm the ConversationRelay WebSocket handshake and message types match Twilio's current ConversationRelay protocol (`setup`, `prompt`, `interrupt`, `dtmf`, `error`; outbound `text`, `end`, `play`), with the Twilio relay message validation. Keep the relay simulator in sync.

## 2. Evidence worker (B9 row of the plan)
After `store_recording` saves the dual-channel WAV to R2 (or a local folder when R2 isn't configured, `RECORDINGS_DIR`, dev only):
- Split the two channels (heckler and agent). Use ffmpeg if present, otherwise pure Python (`wave` / numpy); tests must not need ffmpeg.
- Voice activity per channel (`webrtcvad` if installed, else an energy VAD), giving speech segments.
- Metrics measured from audio: agent response latency (p50/p95, from heckler speech end to agent speech start), overlaps and talk-over, interruptions, silences over 3 s, talk ratio. Store them on the timeline and set `evidence_timing` to `audio` (versus `relay_events` for simulated calls), so the UI stops showing "simulated".
- Align relay-event turns to the audio segments, then cut a ±1.5 s snippet per receipt turn (mono, the agent's channel plus the heckler's, mixed) and save it as `snippets/{workspace}/{call}/{turn}.mp3` or `.wav`.
- Receipts and `getCall` return **signed, short-lived snippet URLs** per evidence row; public report cards get signed URLs for the snippets they show only.
- Judging waits for evidence when a recording is expected, with a timeout fallback to relay timing (`evidence_timing: relay_events`, with a reason).

## 3. Live smoke tool
`uv run python -m heckle.tools.twilio_smoke --to <number>`: checks the settings (account, caller ID, public URLs reachable), places one call to a number the workspace has authorised, waits for the callbacks and the recording, and prints the status, duration, latency metrics and snippet count. It exits cleanly with instructions when credentials are missing. **Do not run it** (no credentials yet). Document it in apps/api/README.md, along with the exact Twilio console steps and the `.env` keys.

## Tests
- Signature: a valid signature passes, a tampered one gets 403, and the proxy URL reconstruction works.
- Idempotency and out-of-order callbacks (completed before in-progress, a duplicated recording callback).
- Status mapping, including voicemail with no judging and no credits.
- Cost and credits use the real duration.
- **Fixture recording:** generate a deterministic dual-channel WAV in the test (tones or noise bursts with known timings) and check that the evidence worker produces the expected segments, latency within ±50 ms, the overlap, and one snippet per receipt turn.
- Signed snippet URLs on `getCall` and report cards, with a moto or stubbed S3.
- The relay protocol messages against recorded Twilio-format JSON.
- The smoke tool exits with instructions when credentials are missing.

## Done means
pytest, ruff, format and mypy green. Leave changes uncommitted; the lead verifies and commits. Do not push. The final message lists every change, the settings, and the Twilio console steps the user must do.
