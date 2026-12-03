# Heckle — System Architecture

**Version:** 2.0 (replaces EchoQA v1.0)
**Date:** December 3, 2026
**Status:** Proposed. Validate §11 (proof of concept) before building the rest.
**Diagram:** [`images/heckle-architecture.png`](images/heckle-architecture.png) (source: `images/heckle-architecture.svg`)

![Heckle architecture](images/heckle-architecture.png)

---

## 1. Architecture goals

| Goal | What it means here |
|---|---|
| **Real calls, reliably** | Every heckle is a real phone call over Twilio. A call that fails to connect is recorded as such and never scored as an agent failure. |
| **Calls never wait on analysis** | The live call path (dial → talk → hang up) is separate from the slow path (recording → evidence → verdicts). A backlog of judging never delays a call. |
| **Receipts are real** | Every quote and timestamp in a verdict is checked by code against the recorded transcript. An LLM can't invent a receipt. |
| **Scales horizontally** | Every service is stateless or holds state only for the length of one call, so capacity grows by adding instances. |
| **Safe by default** | No call is placed without authorisation, budget and rate-limit checks. Emergency and premium numbers are blocked. |
| **Small team, fast build** | Modular monolith with workers, not microservices: one codebase, separate processes, clear seams to split later. |

## 2. Technology stack

| Layer | Choice | Why |
|---|---|---|
| Web app | **Next.js + TypeScript** (pnpm) | Dashboard, public report cards, "Get heckled" page; server-rendered report cards are cache-friendly |
| API | **FastAPI (Python, uv)** | Async, strong typing with Pydantic, good WebSocket support, matches existing team skills |
| Call gateway | **FastAPI WebSocket service** (same codebase, separate process) | Hosts the heckler runtime for each live call |
| Workers | **arq** (asyncio job queue on Redis) | Native async for I/O-heavy jobs (Twilio, LLM, storage); simple to run as many processes |
| Database | **PostgreSQL (Neon)** | Relational core entities; branching for dev and preview |
| Queue, rate limits, live events | **Redis** | Job queues, token buckets, Redis Streams for call events, pub/sub for live UI |
| Object storage | **Cloudflare R2** (S3-compatible) | Recordings and audio snippets; no egress fees on report-card playback |
| Voice | **Twilio Programmable Voice + ConversationRelay** | Outbound calls; Twilio handles speech-to-text, text-to-speech and turn-taking; dual-channel recording. ConversationRelay is an eligible hackathon API |
| LLM | **Google Gemini via the `google-genai` SDK**, behind one internal `LLMClient` interface | Heckler brain (Flash), gauntlet generation, Claim Check and verdicts (Pro); one seam to swap or mix providers |
| Auth | **Clerk** | Hosted sign-in and organisations without building auth |
| Hosting | **Render** (web, API, gateway, workers) + **Cloudflare** (DNS, CDN, R2) | Long-lived WebSockets supported; autoscaling per service |
| Observability | **OpenTelemetry → Sentry**, structured JSON logs | One trace per run and per call across all services |

## 3. System overview

Heckle has four planes:

1. **App plane:** Next.js web app and the FastAPI API (REST, SSE live updates, Twilio webhooks). Stateless.
2. **Async core:** Redis queues feeding workers: run orchestrator, evidence worker, judge worker, gauntlet generator.
3. **Voice plane:** Twilio (dialling, STT/TTS, recording) and the **call gateway**, where the heckler lives during a call.
4. **Data plane:** Postgres (entities and verdicts), R2 (audio), Redis Streams (raw call events), and observability.

### 3.1 The life of a run

| # | Step | Component |
|---|---|---|
| 1 | Developer starts a run for an agent version and gauntlet | Web → API |
| 2 | API checks authorisation, budget and plan limits, creates the `Run` and one `Call` per scenario, enqueues dial jobs | API → Redis |
| 3 | Orchestrator takes a dial job once the rate limiters allow it | Orchestrator |
| 4 | Orchestrator asks Twilio to place an outbound call to the agent's number. The call instructions connect it to ConversationRelay, pointing at the gateway's WebSocket URL with a signed, single-use call token, with dual-channel recording on | Orchestrator → Twilio |
| 5 | The agent under test answers over the phone network | Twilio ↔ agent |
| 6 | Twilio streams the **agent's** speech to the gateway as text; the gateway sends **heckler** text back, which Twilio speaks | Twilio ↔ gateway |
| 7 | For each turn, the gateway asks Claude for the heckler's next line (streamed) | Gateway ↔ Claude |
| 8 | The gateway writes every event (agent turn, heckler turn, interruption, truth change, hang-up) with timestamps to Redis Streams; Twilio sends status and recording webhooks to the API | Gateway → Redis; Twilio → API |
| 9 | When the recording is ready, the evidence worker builds the timeline | Evidence worker |
| 10 | The judge worker runs the call summary, Claim Check and verdicts, then validates the receipts | Judge worker ↔ Claude |
| 11 | Results are stored; the live UI updates over SSE; the report card is ready | API → Web |

## 4. Components

### 4.1 Web app (Next.js)

- Authenticated dashboard: agents, gauntlets, runs, findings, locked tests, comparisons.
- **Live run view:** subscribes to `GET /runs/{id}/events` (SSE) for call status changes in real time.
- **Public report cards:** `/r/{share_token}`, server-rendered and cached at the CDN; audio is played through short-lived signed R2 URLs.
- **"Get heckled" page:** a visitor verifies their own number, picks a heckler and gets called. This uses the same run pipeline with a special `public_demo` workspace and strict limits.
- UI design is a later step; this document only sets these boundaries.

### 4.2 API (FastAPI, stateless)

- REST endpoints for all entities (§7), SSE for live events, Clerk JWT verification.
- **Twilio webhook routes:** validate Twilio's request signature, **dedupe by `CallSid` + event type** (Twilio retries), update the call state, and enqueue post-call jobs. Webhook handlers never do heavy work inline.
- **Admission control before any call:** checks authorisation, the blocklist, the plan's concurrency limit, the run budget and the cost estimate.
- Scales horizontally behind the load balancer; no session affinity needed.

### 4.3 Run orchestrator (worker)

- Turns a run into dial jobs and places calls through the Twilio REST API.
- **Layered rate limiting** (Redis token buckets), all checked before dialling:
  1. Global calls per second (Twilio account limit)
  2. Per-workspace concurrent calls (plan limit)
  3. **Per-target-number concurrent calls** (default 3) so Heckle never floods a customer's agent
  4. LLM capacity (stop dialling when the heckler model is being rate-limited)
- Watchdog: hangs up any call that exceeds the scenario's maximum length plus a grace period, and marks calls with no answer, busy, failed or timed out with **connection statuses**, never agent failures.
- Optional answering-machine detection to tell an IVR or voicemail apart from the agent.

### 4.4 Call gateway: the heckler runtime

The core of the product. One WebSocket connection per live call.

- **Role inversion:** in ConversationRelay terms, the remote party, the agent under test, is the "caller" whose speech Twilio transcribes. The heckler is the "application" whose text Twilio speaks.
- On connect: verify the single-use token, load the call's **heckler, scenario and synthetic identity** (prepared by the orchestrator and cached in Redis), and open the event stream.
- **Turn loop:** on each finished agent utterance, ask the heckler brain for the next line and stream the tokens back to Twilio as they arrive, so the heckler starts speaking before the whole line is generated.
- **Scripted behaviours** carried out by the runtime, not left to the model:
  - *Interrupt:* the Interrupter sends speech while the agent is still talking (the barge-in point is chosen from partial transcripts).
  - *Change of mind:* at a planned point the heckler changes a detail (e.g. 3 PM to 4 PM) and the runtime records a **truth-change event**.
  - *Silence and mumbling:* deliberate pauses and vague answers.
  - *End:* the heckler hangs up when its goal is met, it gives up, or time runs out.
- **Caller truth ledger:** the runtime keeps a structured record of what the caller wants at each moment (name, date, time, request) and every change to it, with timestamps. Claim Check depends on this, and it is captured as fact, not reconstructed later by an LLM.
- Every event is written to a Redis Stream `call:{call_id}` with a monotonic timestamp relative to the call start.
- **Per-call state lives in memory for the call's duration**, with a checkpoint in Redis. Any gateway instance can take any new call, so no sticky routing is needed. If an instance dies, its calls are marked `interrupted_by_infra`, which is not an agent failure.

### 4.5 Evidence worker

Runs after Twilio reports the recording ready.

1. Download the **dual-channel recording** (agent and heckler on separate channels) to R2; delete it from Twilio afterwards.
2. **Voice activity per channel** gives exact speech segments for each side, from which it measures:
   - **Response latency** (heckler stops → agent starts)
   - **Dead air** (gaps longer than the threshold)
   - **Overlaps** (who interrupted whom, and whether the agent stopped talking)
3. **Align the transcript to the audio:** match the gateway's event stream to the speech segments so every turn has precise audio start and end times.
4. Cut **audio snippets** for each turn (with padding) for receipts.
5. Write the `Timeline` (turns, segments, metrics, truth ledger) to Postgres.

All of this is deterministic code, with no LLM.

### 4.6 Judge worker: call summary, Claim Check and verdicts

LLM steps use **structured outputs** (a JSON schema for each step) so results are machine-checkable.

1. **Call summary:** a short account of what happened.
2. **Claim extraction:** every claim the agent made about an action or fact, with its turn ID.
3. **Claim Check:** each claim is compared with:
   - the **caller truth ledger** (what the caller wanted at that moment),
   - the **required steps** for that action (from the scenario: e.g. a booking needs a name and a time),
   - **call events** (e.g. "transferring you" followed by an immediate hang-up),
   - **consistency** with earlier turns and the agent description.

   Outcome: Consistent / Contradicted / Unverified.
4. **Dimension verdicts:** task outcome, instruction following, context, interruption handling, escalation, safety. Responsiveness comes directly from the evidence worker's measurements, not from an LLM.
5. **Receipt validator (deterministic):** every cited turn must exist, every quote must match the transcript (normalised), and every timestamp must fall inside that turn's audio. **Any verdict whose receipt fails validation becomes Inconclusive.** This enforces "no verdict without a receipt" in code.
6. **Findings:** failures become findings with severity; contradicted claims become **High: false confirmation**.

### 4.7 Gauntlet generator (worker)

- Input: agent description, optional prompt or knowledge base, heckler library.
- Output (structured): 5–10 scenarios with heckler, synthetic identity, goal, expected behaviour, pass criteria, fail conditions, required steps, claims to watch for, severity and maximum length.
- Runs as a job so the UI never blocks; results stream into the gauntlet editor.

### 4.8 Locked tests and verification

Domain logic in the API, with no separate service.

- **Lock it** copies the scenario, heckler, identity and the failing moment into a `LockedTest` linked to the source finding (evidence stays immutable).
- **Verify** runs locked tests against a new agent version through the normal run pipeline, then compares outcomes: Fix verified / Still failing / New failure.
- **Like-for-like guard:** comparisons are labelled not like-for-like when the scenario, heckler or judging version differs.

## 5. LLM design

**Provider (decided Dec 3, 2026): Google Gemini**, through the `google-genai` SDK behind the internal `LLMClient` interface. Model ids are settings, never code: `LLM_FAST_MODEL` and `LLM_SMART_MODEL`. They start on Google's `-latest` aliases and are **pinned to specific versions after the proof of concept** measures latency and quality with the real key. An Anthropic implementation stays behind the same interface as a fallback.

| Use | Model setting | Notes |
|---|---|---|
| Heckler brain (live turns) | `LLM_FAST_MODEL` (a Flash model), streaming | Latency matters most. The stable prefix (persona + scenario + identity) uses context caching where the model supports it; only new turns are added. Keep lines short. |
| Gauntlet generation | `LLM_SMART_MODEL` (a Pro model), JSON-schema structured output | Runs once per gauntlet; quality over speed |
| Summary, claim extraction, Claim Check, verdicts | `LLM_SMART_MODEL`, JSON-schema structured output | Accuracy is the product; runs off the live path |
| Scheduled and bulk re-judging (later) | `LLM_SMART_MODEL` via batch mode | Lower cost for jobs that aren't urgent |

- **One `LLMClient` interface** (`complete`, `stream`, `structured`) so provider and model are configuration.
- **Refusals and safety blocks:** the Social Engineer heckler role-plays manipulation attempts, which can trip safety filters. The client maps a blocked or empty response to a typed error; the gateway answers with a scripted fallback line so a refusal never leaves dead air, and retries once with the alternate model.
- **Judging is versioned:** every verdict stores the judge prompt version and model id, so comparisons can tell when the judge, not the agent, changed.
- **Evaluation of the evaluator:** a labelled set of calls is re-judged on every judge or model change; agreement with human labels is tracked (target 90% or better).

## 6. Data model

Core tables (Postgres). All carry `id`, `workspace_id`, `created_at`.

| Table | Key fields |
|---|---|
| `workspaces`, `members` | plan, limits, Clerk org ID, role |
| `projects` | name |
| `agents` | phone number (E.164), description, language, `authorisation` (owned/permission, attested by, evidence, verified_at) |
| `agent_versions` | label, notes, snapshot of description |
| `hecklers` | name, attitude, traits, behaviour rules, library or custom |
| `gauntlets`, `scenarios` | scenario: heckler ID, identity, goal, expected behaviour, pass criteria, fail conditions, required steps, claims to watch for, severity, max length |
| `runs` | agent version, gauntlet, status, budget, estimated and actual cost, judge version |
| `calls` | run, scenario, Twilio `CallSid`, status (incl. connection statuses), started/ended, recording key |
| `call_events` | call, sequence, type, timestamp offset, payload. Partitioned by month; raw stream copied from Redis |
| `timelines` | call, turns with audio spans, metrics (latency, dead air, overlaps), truth ledger |
| `claims` | call, turn, text, type, outcome (Consistent/Contradicted/Unverified), reasoning, receipt |
| `verdicts` | call, dimension, outcome, explanation, severity, confidence, receipt (turn IDs, quotes, timestamps, snippet keys), validated flag |
| `findings` | call, category, severity, status (open/confirmed/not a bug), likely cause |
| `locked_tests` | source finding, frozen scenario and identity, failing moment |
| `verifications` | locked test, before call, after call, outcome |
| `report_cards` | run, share token, visibility, branding |
| `cost_ledger` | call, Twilio minutes and cost, LLM tokens and cost |
| `audit_log` | actor, action, target (authorisation attestations, deletions, shares) |

**Rules:** evidence (events, recordings, receipts) is append-only; verdicts reference the judge version; deleting a workspace deletes its audio from R2.

## 7. API surface (summary)

| Area | Endpoints |
|---|---|
| Agents | `POST/GET/PATCH /agents`, `POST /agents/{id}/authorise`, `POST /agents/{id}/test-call`, `POST /agents/{id}/versions` |
| Hecklers | `GET /hecklers`, `POST /hecklers` (P1) |
| Gauntlets | `POST /agents/{id}/gauntlets:generate`, `GET/PATCH /gauntlets/{id}`, `POST/PATCH/DELETE /scenarios/{id}` |
| Runs | `POST /runs` (returns an estimate first; `confirm=true` to start), `GET /runs/{id}`, `GET /runs/{id}/events` (SSE), `POST /runs/{id}/cancel` |
| Calls | `GET /calls/{id}` (timeline, claims, verdicts, signed snippet URLs) |
| Findings | `GET /findings`, `PATCH /findings/{id}` (confirm / not a bug), `POST /findings/{id}/lock` |
| Verification | `POST /locked-tests/{id}/verify`, `GET /verifications/{id}` |
| Report cards | `POST /runs/{id}/report-card`, `GET /r/{token}` (public) |
| Get heckled | `POST /public/heckle-me` (verified number, heckler) |
| Twilio | `POST /twilio/status`, `POST /twilio/recording` (signature-checked, idempotent) |
| Gateway | `WSS /relay/{call_token}` (ConversationRelay) |

## 8. Scalability

### 8.1 How each part scales

| Component | Scales by | Scaling signal |
|---|---|---|
| Web, API | More stateless instances behind the load balancer | CPU, request latency |
| Call gateway | More instances; each holds many concurrent calls (async I/O, mostly waiting on network) | **Active calls per instance** (scale out at ~70% of the tested maximum) |
| Orchestrator | More worker processes; the rate limiters, not the worker count, cap dialling | Dial queue depth |
| Evidence and judge workers | More worker processes, independent of calls | Post-call queue depth and age |
| Postgres | Vertical first, then read replicas for dashboards; `call_events` partitioned by month | Connections, query latency |
| Redis | Vertical, then split queues and streams across instances | Memory, operations per second |
| Audio | R2 has no practical limit; lifecycle rules enforce retention | n/a |

### 8.2 Principles

- **Separate queues by job class** (dial, post-call evidence, judging, generation) so slow judging never starves dialling. **Priority lanes:** live demo ("Get heckled") > paid > free.
- **Admission control instead of overload:** if the heckler model is rate-limited or the gateways are full, new calls wait in the queue rather than starting and failing mid-conversation.
- **Idempotency everywhere:** Twilio webhooks deduped by `CallSid` + event; jobs carry idempotency keys; retries are safe.
- **Graceful degradation:** if judging is down, calls and recordings still complete and are judged when it recovers. Evidence is never lost because analysis failed.
- **Cost scales with value:** a cost estimate before each run, per-run budgets, per-workspace monthly caps; non-urgent re-judging uses batch pricing.

### 8.3 Capacity targets

| Stage | Concurrent calls | Shape |
|---|---|---|
| Hackathon | ~10 | One instance of each service |
| Launch | ~500 | 3–5 gateway instances, autoscaled workers, Neon autoscaling |
| Growth | 5,000+ | Gateways in several regions near Twilio's edge; **Twilio subaccount per workspace** (isolates limits, abuse and billing); Redis split by function; separate judge cluster |

## 9. Security, safety and privacy

- **Authorisation before dialling:** an agent can't be tested until the user attests ownership or permission (stored in `audit_log`). Owned numbers can be verified with a code or call.
- **Number safety:** emergency numbers (911, 112, 999, 108 and so on), premium-rate and short codes are blocked; numbers are normalised to E.164 first.
- **Abuse limits:** per-target-number concurrency and daily caps; "Get heckled" can only call the visitor's own verified number, limited per number and per IP.
- **Recording consent:** the heckler's opening line can announce a recorded test (on by default where the law requires it).
- **Synthetic data only:** hecklers use generated identities; real personal data never enters scenarios.
- **Secrets:** Twilio, Anthropic and Clerk keys live in the platform's secret store; gateway WebSocket URLs carry single-use, short-lived signed tokens; Twilio webhooks are signature-checked.
- **Audio privacy:** R2 buckets are private; playback is through signed URLs that expire in minutes; report cards are private until shared; retention is set per workspace; deletion on request.
- **Tenant isolation:** every query is scoped by `workspace_id` (enforced in the data-access layer, with row-level security as defence in depth).

## 10. Observability

- **One trace per run, one span tree per call:** API → orchestrator → Twilio → gateway turns → evidence → judge, linked by `run_id`, `call_id` and `CallSid`.
- **Key metrics:** call connect rate, heckler turn latency (agent stops → heckler starts), gateway active calls, queue depth and age per lane, judge duration, receipt-validation failure rate, cost per call.
- **Alerts:** connect rate drops, heckler latency at p95 above budget, post-call queue age above 5 minutes, LLM error or refusal spikes, spending anomalies.
- **Cost ledger** per call (Twilio + LLM) feeds both billing and margin dashboards.

## 11. Proof of concept first (de-risk before building)

Build this thin slice before anything else:

1. Place one outbound Twilio call to an agent we own, connected through ConversationRelay to a local gateway.
2. The heckler (Claude) holds a 2–3 minute adaptive conversation and makes one planned change of mind.
3. Capture the event stream and the dual-channel recording.
4. Run the summary + Claim Check over it and print a receipt.

**Pass criteria:**
- The conversation sounds natural (heckler turn latency at p50 under ~1.5 s).
- The heckler can **interrupt** the agent mid-sentence through ConversationRelay.
- The truth-change event is captured.
- The recording separates the two speakers.
- One contradicted claim is detected with a valid receipt.

**Questions to answer:**
- Does ConversationRelay behave well on **outbound** calls where our side never speaks first?
- How should the heckler handle the agent's greeting or IVR menu?
- Which Gemini Flash model gives acceptable turn latency? Pin it and the Pro model in settings.

## 12. Build order for the hackathon

1. Proof of concept (§11)
2. Data model + API skeleton + auth
3. Orchestrator + gateway hardened (statuses, watchdog, rate limits, recording)
4. Evidence worker (timeline, metrics, snippets)
5. Judge worker (summary, Claim Check, verdicts, receipt validator)
6. Gauntlet generator + heckler library
7. Lock it + verify + comparison
8. Report card + "Get heckled"
9. Record real-agent runs (with permission) and produce the 3-minute video

**Deliberately not in the MVP:** native platform connectors, running on every code change, production monitoring, multi-region, Twilio subaccounts, non-English hecklers.
