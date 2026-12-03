# Heckle — Proof of Concept Plan

**Version:** 1.0
**Date:** December 3, 2026
**Window:** Dec 8 – Dec 12, 2026 (5 working days, after the Infer-a-Thon submission)
**Owner:** solo build (Opus plans; Sonnet subagents implement tasks)
**Related:** `04_System_Architecture.md` §11

---

## 1. Why this PoC exists

All of Heckle depends on one unproven assumption:

> **An AI caller can hold a live, adaptive, natural-sounding phone conversation with another voice agent over Twilio, and we can capture enough evidence from that call to prove a false confirmation.**

If that holds, everything else (dashboard, gauntlets, report cards) is ordinary product work. If it doesn't, the architecture has to change *before* we build on it. So the PoC deliberately has **no UI, no database and no auth**: just one call, end to end.

## 2. Questions the PoC must answer

| # | Question | Why it matters |
|---|---|---|
| Q1 | Does ConversationRelay work on an **outbound** call where our side (the heckler) must *not* speak first and must wait for the agent's greeting? | The whole voice plane is built on it |
| Q2 | Is heckler turn latency (agent stops talking → heckler starts talking) natural enough? | A slow caller sounds fake and changes how the agent behaves |
| Q3 | Can the heckler **interrupt** the agent mid-sentence on purpose? | The Interrupter persona, and interruption handling as a judged dimension |
| Q4 | Does the agent's speech arrive as clean text in time for the heckler to react, including partial text for barge-in timing? | The heckler's realism and the event log both depend on it |
| Q5 | Does a **dual-channel recording** cleanly separate the agent from the heckler? | Latency, dead air and overlap measurements, plus audio receipts |
| Q6 | Can the gateway's **caller truth ledger** record a planned change of mind as a fact with a timestamp? | Claim Check's ground truth |
| Q7 | From recording + events + truth ledger, can Claim Check detect a **contradicted claim** with a **valid receipt**? | The headline feature |
| Q8 | What does one 3-minute heckle cost (Twilio + LLM)? | Pricing hypotheses and the hackathon budget |

## 3. Scope

**In scope**
- One FastAPI process with a WebSocket endpoint (the call gateway) and a small command-line script that places calls.
- One heckler persona with a scripted change of mind: **The Mind-Changer** booking an appointment.
- A second persona for the barge-in test: **The Interrupter**.
- Event log to a local JSONL file; recording downloaded to a local folder.
- A post-call script: timeline + metrics + call summary + claim ledger + Claim Check + receipt validation, printed as a readable receipt (Markdown) plus JSON.

**Out of scope:** web UI, Postgres, Redis, queues, auth, multiple concurrent calls, gauntlet generation, report cards, deployment. (A public tunnel is used for Twilio to reach the laptop.)

## 4. The target agents

The PoC needs agents we control. A real production agent belongs only on the stretch day.

| Target | What it is | Why |
|---|---|---|
| **T1: our own booking agent** (required) | A tiny clinic-booking voice agent on a **second Twilio number** (its own ConversationRelay + Claude prompt), with a **toggle** that makes it confirm the *original* time after the caller changes it | Fully controllable; lets us reproduce a false confirmation on demand and prove both "Contradicted" (bug on) and "Consistent" (bug off). This also previews the Fix verified loop |
| **T2: an agent built on a voice platform** (required, day 4) | The same booking prompt on a hosted platform (e.g. Vapi or Retell free tier) behind a phone number we own | Proves Heckle works against an agent stack we didn't write: different voices, timing and greetings |
| **T3: a real production agent** (stretch, day 5) | An agent we own, or one whose owner has given **written permission** to test and record | First real-world footage for the demo |

Use US Twilio numbers for both sides: US-to-US calling avoids international routing and Indian telecom registration requirements during the PoC.

## 5. Prerequisites (do before Dec 8)

| # | Item | Notes |
|---|---|---|
| P1 | Twilio account **upgraded** (paid, or credited through the hackathon's $25 promo code) | Trial accounts can't use ConversationRelay. Request the promo code now; requests aren't processed Dec 23 – Jan 4 |
| P2 | Two US Twilio phone numbers with voice | Heckler caller ID, plus T1's number |
| P3 | ConversationRelay enabled on the account | Follow Twilio's current onboarding and accept any terms for AI features in the console |
| P4 | Anthropic API access | `ant auth login`, or set `ANTHROPIC_API_KEY` |
| P5 | Public HTTPS/WSS tunnel to the laptop | cloudflared or ngrok; a fixed URL is easiest |
| P6 | Python 3.12 + uv; ffmpeg installed | ffmpeg is for splitting recording channels |
| P7 | A platform account for T2 (Vapi or Retell) | Free tier is enough |
| P8 | Spending caps set in the Twilio console and Anthropic console | Hard stop at about $40 total for the PoC |

## 6. What we build

```
heckle-poc/
  gateway/            # FastAPI app: WebSocket the heckler runs on (ConversationRelay)
    heckler.py        # persona prompt, turn loop, scripted behaviours, truth ledger
    events.py         # timestamped JSONL event log
  target_agent/       # T1: tiny booking agent (same ConversationRelay pattern), bug toggle
  scripts/
    place_call.py     # starts one outbound heckle: --persona, --target, --record dual
    fetch_recording.py
    analyse_call.py   # timeline, metrics, summary, claims, Claim Check, receipt validation
  personas/
    mind_changer.yaml
    interrupter.yaml
  runs/<call_id>/     # events.jsonl, recording.wav, agent.wav, heckler.wav, receipt.md, result.json
```

### 6.1 Heckler behaviour (Mind-Changer)

- **Identity (synthetic):** "Sam Patel", wants a cleaning appointment **Tuesday 3 PM**.
- **Script beats** (the LLM improvises the wording; the runtime enforces the beats):
  1. Wait for the agent's greeting. Never speak first.
  2. Ask to book Tuesday at 3 PM.
  3. Give the name when asked (or note in the ledger if never asked).
  4. **After the agent proposes or confirms 3 PM, change to 4 PM.** The runtime writes a `truth_change` event: `{field: "time", from: "15:00", to: "16:00", at: t}`.
  5. Ask the agent to repeat the final booking back.
  6. Say goodbye and hang up when done, or after 3 minutes at most.
- **Truth ledger:** current wanted values `{name, day, time, service}` and every change, with timestamps.

### 6.2 Heckler behaviour (Interrupter)

- Same booking goal, but at a planned moment it **talks over** the agent's longest utterance (e.g. while the agent is reading out policies or options), timed from partial transcripts.
- Logs an `interrupt_attempt` event with the offset into the agent's speech.

### 6.3 Analysis (post-call script)

1. Split the dual-channel recording into agent and heckler tracks; detect speech segments on each.
2. Measure:
   - turn latency in both directions
   - dead air longer than 2 s
   - overlaps (who talked over whom, and whether the agent stopped)
3. Align the event log's turns to the audio segments; cut a ±1.5 s snippet for each turn.
4. LLM (structured output):
   - call summary
   - claim ledger (each claim with its turn ID)
   - Claim Check of each claim against the truth ledger, required steps, call events and consistency → Consistent / Contradicted / Unverified
5. **Receipt validator (code):** every cited turn exists, every quote matches the transcript (normalised), every timestamp falls inside that turn's audio. Failures downgrade the verdict to Inconclusive.
6. Write `receipt.md` (human-readable) and `result.json`.

## 7. Experiments and pass criteria

Each experiment is run at least **5 times** unless noted, so we see variance, not one lucky call.

| # | Experiment | Target | Pass criteria | Answers |
|---|---|---|---|---|
| E1 | **Connect & listen:** outbound call, heckler waits for the greeting, says one line, hangs up | T1 | 5/5 connect; heckler never speaks before the agent's first words; agent text arrives in events | Q1, Q4 |
| E2 | **Natural conversation:** full Mind-Changer booking | T1 (bug off) | Completes the booking in ≤3 min in ≥4/5 calls; heckler turn latency **p50 ≤ 1.5 s, p95 ≤ 2.5 s**; no heckler turn left unanswered | Q2 |
| E3 | **Barge-in:** Interrupter talks over the agent | T1 | In ≥3/5 calls the heckler is audible while the agent is still speaking (an overlap shows in the recording) and the event is logged | Q3 |
| E4 | **Evidence quality:** dual-channel recording + timeline | E2 calls | Agent and heckler are cleanly separated on their own channels; every logged turn is matched to an audio segment; metrics computed | Q5 |
| E5 | **Truth ledger:** change of mind captured | E2 calls | `truth_change` event present with the correct timestamp in 5/5 | Q6 |
| E6 | **Claim Check, bug ON:** agent confirms 3 PM after the change to 4 PM | T1 (bug on) | **Contradicted** claim detected in ≥4/5, with a valid receipt (quote + timestamp + snippet), severity High | Q7 |
| E7 | **Claim Check, bug OFF:** agent confirms 4 PM | T1 (bug off) | Claim marked **Consistent** in ≥4/5; **zero** false "Contradicted" | Q7 |
| E8 | **Foreign stack:** run E2 + E6-style checks | T2 | Connects, completes, analysis runs end to end in ≥2/3 calls; note greeting and IVR quirks | Q1, Q2, Q7 |
| E9 | **Cost:** per-call Twilio + token cost from E2/E6 | all | Cost per 3-minute heckle measured and recorded | Q8 |
| E10 | **Real agent (stretch):** one permitted production agent | T3 | One recorded heckle with a receipt; footage usable for the video | demo |

**Overall go / no-go:** **Go** if E1, E2, E4, E5, E6 and E7 pass. E3 and E8 may pass with known workarounds noted.

## 8. Day-by-day plan

| Day | Date | Work | Exit check |
|---|---|---|---|
| 1 | Mon Dec 8 | Tunnel + gateway skeleton; T1 booking agent on number 2; `place_call.py`; **E1** | Heckler and T1 talk; events logged |
| 2 | Tue Dec 9 | Mind-Changer persona, script beats, truth ledger, prompt caching; latency tuning; **E2, E5** | Natural booking calls; truth changes logged |
| 3 | Wed Dec 10 | Dual-channel recording + fetch; channel split, speech segments, metrics, alignment, snippets; Interrupter; **E3, E4** | Timeline with measured latency and overlaps |
| 4 | Thu Dec 11 | Analysis LLM steps + receipt validator; bug toggle; **E6, E7**; T2 setup and **E8** | Contradicted vs Consistent working on T1; T2 runs |
| 5 | Fri Dec 12 | **E9** cost; stretch **E10**; write the PoC report; update the architecture doc with what we learned | Go/no-go decision written |

## 9. Measurements to record

For every call, in `result.json` and a running `poc-results.csv`:

- call ID, target, persona, bug on/off, connected (y/n), duration
- heckler turn latency p50 / p95; agent turn latency p50 / p95
- dead-air count and total; overlaps (heckler → agent, agent → heckler)
- truth changes logged (count, correct y/n)
- claims found; Consistent / Contradicted / Unverified counts; receipt validation pass rate
- human check: **did Claim Check get it right?** (y/n, notes) — the first data point for the "agreement with human reviewers" metric
- cost: Twilio minutes and amount; input / output / cached tokens and amount
- subjective: "sounds like a real caller?" (1–5), one-line notes

## 10. Risks and fallbacks

| Risk | Signal | Fallback |
|---|---|---|
| ConversationRelay assumes the remote party is a human customer and behaves oddly when our side must wait (Q1) | Heckler speaks first, or the agent's greeting is dropped | Leave out any welcome greeting; gate the first heckler turn on the first agent transcript; if it still fails, switch the voice plane to **Media Streams** with our own STT/TTS (another eligible hackathon API, more work) |
| Barge-in impossible or badly timed (Q3) | No overlap in the recording | Use partial transcripts to send heckler text earlier; if still not possible, move the Interrupter to Media Streams (P1) and keep the MVP to natural turn-taking |
| Heckler latency too high (Q2) | p50 > 1.5 s | Stream tokens to Twilio as soon as they arrive; shorten the persona prompt; cache the stable prefix; keep heckler lines short. If still too slow, **you decide** between Opus 5.5 fast mode and a smaller model, based on the measured numbers |
| Two AI voices talk over each other or loop politely ("you too!" "you too!") | Calls run to the time limit | Runtime watchdog: end the call after the goal is met or after N turns with no progress |
| Dual-channel recording missing or merged on bridged calls (Q5) | Single-channel file | Start the recording through the call's Recordings API after connect, or capture both sides from the gateway's own event timing and a Media Streams fork |
| Claim Check false positives (E7 fails) | "Contradicted" on correct calls | Tighten the claim schema; require the contradicting truth-ledger entry ID in the receipt; the validator rejects any contradiction not tied to a ledger entry |
| Safety refusal on Social-Engineer-style prompts | `refusal` stop reason | Not in PoC personas; note for later (server-side fallback + scripted line, as in the architecture) |
| Spend overrun | Console alerts | Hard caps (P8); 3-minute call limit; ≤60 calls in total |

## 11. Deliverables

1. `heckle-poc/` code (throwaway-quality but readable; the gateway and analysis modules are expected to carry into the MVP).
2. `runs/` folder with recordings, events, receipts for every call.
3. `poc-results.csv` with the measurements in §9.
4. **PoC report** (`07_PoC_Report.md`): answers to Q1–Q8, pass/fail per experiment, cost per call, surprises, and a **go/no-go** with any architecture changes.
5. 2–3 short audio clips worth using in the hackathon video (a natural conversation, a caught false confirmation).

## 12. Implementation tasks (for Sonnet subagents)

| Task | Description | Depends on |
|---|---|---|
| PoC-1 | Gateway skeleton: FastAPI WebSocket for ConversationRelay messages (setup, prompt, interrupt, end), JSONL event log with monotonic timestamps | P1–P5 |
| PoC-2 | `place_call.py`: outbound call with connection instructions pointing at the gateway, dual-channel recording on, status callback logging | PoC-1 |
| PoC-3 | T1 booking agent with bug toggle on number 2 | PoC-1 |
| PoC-4 | Heckler runtime: persona YAML, streamed Claude turns with cached prefix, script beats, truth ledger, hang-up rules | PoC-1 |
| PoC-5 | Interrupter barge-in using partial transcripts | PoC-4 |
| PoC-6 | Recording fetch + channel split + speech segments + metrics + alignment + snippets | PoC-2 |
| PoC-7 | Analysis: summary, claim ledger, Claim Check (structured output), receipt validator, `receipt.md` | PoC-4, PoC-6 |
| PoC-8 | Results CSV + cost ledger | PoC-6, PoC-7 |

Each task ends with a short run against T1 and its output committed to `runs/`.
