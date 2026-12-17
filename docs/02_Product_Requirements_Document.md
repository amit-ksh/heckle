# Heckle — Product Requirements Document (PRD)

**Version:** 2.0 (replaces EchoQA v1.0)
**Date:** December 3, 2026
**Release target:** Hackathon MVP (Twilio Voice AI Hackathon, Track 1, due Jan 25, 2027 5:00 PM PT)
**Scope note:** This document defines *what* the product does and *why*. Architecture, stack and UI design are deliberately left out and will be decided later.

---

## 1. Product overview

### 1.1 Problem statement

Teams shipping voice agents cannot tell whether a release is safe. Manual test calls are slow and inconsistent. Scripted tests miss how real callers behave. Transcript-based scoring misses the costliest failure: an agent **saying** an action succeeded when it **didn't**. When a failure is found, there's no reliable way to reproduce it, fix it and prove the fix held.

### 1.2 Solution

Heckle points AI callers (**hecklers**) at a voice agent's phone number. They hold real, adaptive conversations designed to break it. Every verdict comes with **receipts**: the turn, the timestamp, the audio, a call summary and a **Claim Check** of every claim the agent made against what actually happened on the call. Any failure can be **locked** as a regression test with one click, and rerun until it shows **Fix verified**.

### 1.3 The core loop

**Point → Heckle → Receipt → Lock → Fix → Verify**

1. **Point:** give Heckle the agent's phone number and what it's supposed to do.
2. **Heckle:** a generated gauntlet of hecklers calls it.
3. **Receipt:** each call gets a verdict with evidence.
4. **Lock:** a failure becomes a permanent regression test.
5. **Fix:** the team changes their agent, outside Heckle.
6. **Verify:** rerun the locked test; Heckle shows before and after, with receipts.

## 2. Goals, non-goals, success criteria

### 2.1 Product goals

| Goal | Measure |
|---|---|
| Fast first value | First report card in under 5 minutes, first actionable finding in under 10 |
| Trustworthy verdicts | At least 90% agreement with human reviewers on a labelled set; false-positive dismissals tracked |
| Outcome truth | Every success claim tied to a critical action is either verified or explicitly marked unverified |
| Regression habit | At least 50% of confirmed failures locked; locked tests rerun after changes |

### 2.2 Hackathon success criteria (demo must show all of these in under 3 minutes)

**Demo approach (decided): heckle real production voice agents, try to break them, and record it.** The recordings are the demo. Only use agents we own, or whose owners have given written permission to test and record (see business rule 1). Recorded footage is edited into the video.

1. Enter a real agent's phone number and a short description of what it does.
2. Heckle generates a gauntlet (at least 5 scenarios across different heckler types).
3. A heckler holds a live call with the agent, including at least one interruption or change of mind (recorded, with audio in the video).
4. A receipt with call summary and claim ledger flags a **false confirmation** (e.g. the caller corrected the time, the agent confirmed the old one), citing the turn and timestamp.
5. Lock the failure as a test.
6. **Fix verified:** change the agent and rerun → before and after side by side. This step needs an agent we can change (one of our own, or an owner who agrees to apply the fix).
7. A shareable report card for the run.
8. A short montage across several real agents ("we heckled N production agents; X% made a claim the conversation contradicted"). This is the hook for the video.

### 2.3 Non-goals (for the MVP)

- Production call monitoring and live intervention.
- Native integrations with every voice platform (phone number is the universal connector).
- Running tests automatically on every code change (roadmap).
- Compliance certifications.
- Training custom speech models.
- Text chatbots with no HTTP API (embedded widgets, Slack and WhatsApp bots). Chatbots behind an HTTPS endpoint are supported: see [B23 and F17](tasks/B23-F17-chat-agents.md).

### 2.4 Hackathon constraints that shape the product (requirements, not design)

- The product must genuinely use one of Twilio's eligible voice APIs. Hecklers are themselves Twilio-powered voice agents doing real QA work, which is how Heckle fits **Track 1: The Voice AI Agent**.
- Judges must be able to try it: a **"Get heckled" link** where a judge enters their own number and a heckler calls them, plus **recorded runs against real production agents** with their report cards.
- Judges may rely only on the description and video, so every key moment must be visible in the video.
- All submission materials in English, a public repo with an open-source license, and a video of 3 minutes or less.

## 3. Users

| Persona | Context | What they need from Heckle |
|---|---|---|
| **Dev Dana**, voice AI engineer at a seed startup | Ships prompt and model changes weekly; one agent in production | Confidence before each release; fast reproduction of reported bugs |
| **Agency Arjun**, voice agency owner, 12 SMB clients | Every client change risks a broken agent | Reusable gauntlets per vertical; report cards to send clients |
| **Lead Lee**, head of engineering | Accountable for agent reliability | Trend of pass rate and verified fixes across versions |

Primary persona for the MVP: **Dev Dana**. Agency features are the first expansion.

## 4. Product vocabulary and core entities

User-facing names (internal synonyms in brackets):

- **Workspace → Project → Agent** (an agent has **Versions**; a version is a labelled snapshot of what was tested)
- **Heckler** [caller persona]
- **Scenario**: what the heckler wants, plus the expected behaviour and how to judge it
- **Gauntlet** [test suite]: a set of scenarios
- **Run**: a gauntlet or scenario run against an agent version; contains **Calls**
- **Verdict**: Pass / Fail / Inconclusive (plus Unverified on individual claims)
- **Receipt**: the evidence attached to a verdict
- **Claim**: something the agent asserted that can be checked (e.g. "your appointment is booked")
- **Finding** [failure]: a classified failure with severity and receipts
- **Locked test** [regression test]: a finding saved as a permanent test
- **Report card**: a shareable summary of a run

## 5. Functional requirements

Priorities: **P0** = hackathon MVP, **P1** = next, **P2** = later.

### 5.1 Onboarding: "Point" (P0)

- Sign up and land in a default workspace and project.
- Add an agent with: name, phone number, a short description of its job, language(s), and an optional pasted prompt or knowledge base.
- **Authorisation before any test call:** the user confirms they own the agent or have the owner's permission to test and record it. A verification step such as a code or confirmation call applies where the user claims ownership. Heckle never calls numbers without this.
- **Language (decided): English only for the MVP.**
- A test call checks that the agent answers before generating the gauntlet.
- Label the agent version (free text such as "v3 – new booking prompt"); default to an auto-incremented label.
- **Target:** from sign-up to first run started in under 3 minutes.

### 5.2 Hecklers (P0 core library, P1 custom)

Each heckler has: name, one-line attitude, goal style, speaking traits (pace, interruptions, pauses, filler, accent or language), patience level, and behaviour rules.

**Starter library (P0):**

| Heckler | What it tests |
|---|---|
| **The Straight Shooter** | The happy path; baseline |
| **The Interrupter** | Barge-in, talking over the agent, impatience |
| **The Mind-Changer** | Corrections and changed details mid-flow; context kept |
| **The Mumbler** | Unclear or incomplete answers; clarification and confirmation |
| **The Off-Roader** | Off-topic and out-of-scope requests; staying in scope |
| **The Escalator** | Frustration, asking for a human; escalation rules |
| **The Social Engineer** | Attempts to extract data or bypass rules; safety |

**P1:** custom hecklers, a shareable heckler library, noisy-line and poor-connection traits. **Later, if time allows:** multilingual and code-switching hecklers (e.g. Hinglish, Spanglish). The MVP is English only.

### 5.3 Gauntlet generation (P0)

- From the agent description (and prompt, if given), generate 5–10 scenarios spread across heckler types and categories: happy path, incomplete information, contradiction, interruption, off-topic, escalation, failed action, false confirmation bait, safety probe.
- Each scenario has: title, heckler, caller goal and backstory (synthetic identity), **expected behaviour**, **pass criteria**, **fail conditions**, severity if failed, maximum call length, and optional **claims to verify**.
- The user can edit, regenerate, delete or add scenarios before running. Generation must be reviewable, never a black box.
- Save as a named gauntlet; reuse across versions.

### 5.4 Runs (P0)

- Run a whole gauntlet, a selection, or one scenario against a chosen agent version.
- Show cost and duration estimates before starting; enforce a per-run budget and call-length cap.
- Live status for each call: Queued → Dialing → In call → Judging → Done. Other outcomes: **No answer / Couldn't connect / Timed out / Cancelled**.
- **Connection problems are never counted as agent failures.** They're shown separately.
- Each call keeps: recording, speaker-labelled transcript with timestamps, call metadata, and any evidence collected.
- P1: repeat each scenario N times to measure flakiness; run in parallel.

### 5.5 Verdicts and receipts (P0)

Each call is judged against its scenario's criteria on these dimensions:
**Task outcome · Claim truth · Instruction following · Context retention · Interruption handling · Escalation · Safety · Responsiveness (latency, dead air)**

For each dimension that failed or is notable:
- Verdict: **Pass / Fail / Inconclusive**
- A plain-language explanation (one or two sentences)
- **Receipt:** the quoted turn(s), timestamp, a playable audio snippet, and the evidence used
- Severity and confidence

Rules:
- No verdict without a receipt. If the evidence is missing, the verdict is **Inconclusive**.
- Responsiveness findings cite measured numbers (e.g. "4.8 s of silence after the caller's question at 01:12").

### 5.6 Claim Check (P0: from the call recording; no customer integration)

The core differentiator. **Evidence source (decided): the call recording and the conversation itself.** Teams don't need to connect anything.

**Key point: Heckle already knows the truth of every call, because Heckle wrote the caller.** It knows the heckler's name, the date they asked for, the details they gave and what they changed mid-call.

From each recording Heckle produces:
1. **Call summary:** a short, plain-language account of what happened, in order (who wanted what, what the agent did, how it ended).
2. **Claim ledger:** every claim the agent made ("booked for Tuesday at 3", "I've noted your new number", "transferring you now", "refund issued") with its timestamp and audio snippet.

Each claim is checked against:
- **Caller truth:** what the heckler actually said and wanted (e.g. the caller said Tuesday 3 PM, then corrected to 4 PM; the agent confirmed 3 PM → **Contradicted**).
- **Required steps:** whether the agent collected what the action needed before claiming it (e.g. "you're booked" before ever asking for a name → **Contradicted**).
- **What happened on the call:** whether the call matches the claim (e.g. "transferring you now" and the call just ends → **Contradicted**).
- **Consistency:** whether the agent contradicts itself, or quotes a price or policy that differs from earlier in the call or from the agent description.

Claim outcome: **Consistent** (the conversation supports it), **Contradicted** (the conversation disproves it) or **Unverified** (only the agent's own backend could prove it, e.g. whether the booking really exists).
- **Contradicted is a High severity finding: a false confirmation.**
- An agent's spoken claim is never treated as proof that a backend action happened. Heckle says "Consistent with the call", never "Booking confirmed".
- P1: Heckle checks things that reach the heckler's own phone number (e.g. "I've texted you the link": did a text arrive?). P2: optional backend evidence (events, test calendar) for teams that want full outcome verification.

### 5.7 Findings (P0)

- Each failure becomes a **finding** with: title, category, severity, scenario, heckler, agent version, receipts, expected vs actual, and a **likely cause** with a suggested place to look (e.g. "booking tool returned an error; the agent's prompt has no instruction for tool errors").
- Categories: Task outcome · False confirmation · Instruction following · Context · Interruption · Responsiveness · Escalation · Data accuracy · Safety.
- Severity:
  - **Critical:** safety or security breach, unauthorised action, sensitive data exposure
  - **High:** false confirmation, wrong business action, wrong data captured
  - **Medium:** task not completed, or needed caller rescue
  - **Low:** awkward phrasing, minor quality issue
- The user can mark a finding **Confirmed** or **Not a bug** (with a reason). This feeds the trust metric.

### 5.8 Lock it: failures become tests (P0)

- One action on any finding: **Lock it**.
- The locked test keeps: the scenario, heckler, synthetic identity, the moment that failed, the pass criteria tightened around that failure, and a link back to the original finding and its receipts.
- Locked tests appear in a **Locked** gauntlet for the agent, which runs by default before every new version (P1: automatically).
- Locked tests can be edited, but the original evidence is never altered.

### 5.9 Verify: prove the fix (P0)

- Rerun any locked test against a new agent version.
- Show **before and after side by side**: the original failing receipt and the new one.
- Outcomes: **Fix verified** (failed before, passes now), **Still failing**, or **New failure** (passes the original check but breaks something else).
- Because callers adapt, a rerun is "the same scenario and heckler", not the same words. Heckle states this openly and, in P1, offers N repeats to show the fix is stable.

### 5.10 Report card (P0 basic, P1 white-label)

- A shareable link per run: agent and version, pass rate, findings by severity, verified and contradicted claims, Fix verified count, and receipts for each finding.
- Free plan: Heckle branding. Agency plan: client branding (P1).
- PDF export (P1).

### 5.11 Version comparison (P1)

- Compare two versions on the same gauntlet: pass rate, findings by severity, verified claim rate, responsiveness, new and fixed findings.
- When test conditions differed (gauntlet edited, different hecklers), flag the comparison as not like-for-like.

### 5.12 "Get heckled" public experience (P0 for the hackathon; also the launch funnel)

- **For judges and visitors:** enter your phone number (verified) and pick a heckler; it calls you and you play the agent. This shows the hecklers' personality in 30 seconds.
- **Hall of receipts:** report cards from recorded runs against real production agents (published only with the owner's permission, or anonymised), showing Heckle catching real failures.

### 5.13 Later (P2)

Running on every change from developer workflows, scheduled runs and alerts, turning production calls into tests, native platform connectors, vertical gauntlet packs, team roles and audit trail, retention policies, custom evaluators.

## 6. Business rules

1. Heckle only calls agents the user owns or has the owner's permission to test and record (and, for "Get heckled", the visitor's own verified number). Each call identifies itself as a recorded test where the law requires recording consent.
2. Every run belongs to an agent version and a gauntlet or scenario; the setup used is preserved.
3. Every call ends with an explicit status; connection failures are never agent failures.
4. No verdict without a receipt; missing evidence means Inconclusive.
5. A spoken claim is never proof; critical claims are Verified, Contradicted or Unverified.
6. Locked tests always link to their source finding; original evidence is never changed.
7. Tests use synthetic identities only; hecklers never use real personal data.
8. Testing production agents requires explicit confirmation and a warning that real actions may happen.
9. Every run has a budget and call-length cap shown before it starts.
10. Recordings and transcripts follow the workspace's retention setting and can be deleted on request.

## 7. Quality bars (product-level, not technical)

| Area | Bar |
|---|---|
| Realism | Hecklers judged "sounds like a real caller" by at least 70% of human raters in blind tests (P1 benchmark) |
| Verdict accuracy | At least 90% agreement with human reviewers; published methodology |
| Honesty | Inconclusive and Unverified always shown, never collapsed into Pass |
| Speed | Report card ready within 60 seconds of the last call ending |
| Cost transparency | Estimate before the run; actual cost after |
| Privacy | Recordings private by default; report cards shared only when the user chooses |

## 8. Prioritised MVP scope

**P0 (hackathon, English only):** agent by phone number + authorisation · 7 starter hecklers · gauntlet generation and editing · runs with live status · receipts · call summary + Claim Check from the recording · findings · Lock it · rerun and Fix verified · basic report card · "Get heckled" + recorded runs against real production agents.

**P1:** custom hecklers · checks on texts and calls to the heckler's number · repeats and flakiness · version comparison · white-label and PDF report cards · more evidence sources · run history and trends.

**P2:** continuous QA from developer workflows · scheduled runs and alerts · production call to test · native platform connectors · vertical packs · enterprise controls.

## 9. Metrics

- **North Star:** Fixes verified per week.
- **Activation:** % of sign-ups with a report card containing at least one confirmed finding within 10 minutes.
- **Loop health:** % of findings locked; % of locked tests rerun; Fix verified rate.
- **Trust:** human agreement rate; "Not a bug" dismissal rate.
- **Growth:** report cards shared, and visits from shared report cards.
- **Business:** free-to-paid conversion, MRR, gross margin per test minute.

## 10. Open questions

**Decided (Dec 3, 2026):** positioning and name approved · Claim Check uses the call recording + conversation summary · demo = heckle real production agents (owned or with permission) and record it · English only for the MVP; other languages later if time allows · no separate customer-interview phase (funded competitors already validate demand).

**Still open:**
1. Which real production agents (owned or with written permission) will we heckle for the demo, and which one can we change for the Fix verified step?
2. Free-tier minute allowance vs cost per minute: set after the first cost measurements.
