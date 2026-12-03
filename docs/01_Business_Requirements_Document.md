# Heckle — Business Requirements Document (BRD)

**Version:** 2.0 (replaces EchoQA v1.0)
**Date:** December 3, 2026
**Category:** Voice AI quality assurance
**One-liner:** Heckle sends AI callers to break your voice agent, then shows you the receipts.

---

## 1. The one-paragraph pitch

Voice agents now book appointments, take payments and qualify leads, but nobody can say whether a release is safe to ship. Teams test by phoning their own agent, again and again, and still find out from customers that it told a caller "you're all booked" when the booking API had returned an error. Heckle gives each team a set of AI callers that interrupt, change their minds, mumble, code-switch between languages and try social engineering. Each run produces a bug report backed by evidence: the exact moment, the audio, a summary of the call, and a check of every claim the agent made ("the caller changed the time to 4 PM; the agent confirmed 3 PM"). Every failure becomes a test with one click, so the same bug can't ship twice.

**Wedge:** connect any voice agent by its phone number. No SDK, no platform lock-in. The first report arrives in under five minutes.

## 2. Problem

### 2.1 What teams are dealing with

1. **Testing is manual.** Developers phone their own agent dozens of times a day. Founders of a YC voice-QA company reported spending 10–12 hours manually testing a single agent before they built tooling. That is the normal state of the craft.
2. **Demos pass; real callers don't.** Agents handle the happy path and fail when real callers interrupt, correct themselves, go off topic, stay silent, speak with an accent or mix languages.
3. **Agents lie about outcomes.** The most expensive failure is the **false confirmation**: the agent says the action succeeded when the tool call failed, timed out or was never made. A transcript reads as a success, so an LLM grading the transcript also passes it.
4. **Every change is a gamble.** A prompt tweak, a model swap or a new voice can quietly break flows that used to work. Most teams have no regression suite, only memory and hope.
5. **Scores aren't fixes.** Dashboards with 50–500 metrics say quality dropped but not which turn broke, why, or whether the fix worked.

### 2.2 Who is hurt and how much

- **The business deploying the agent** loses bookings and payments, collects wrong data, escalates calls it didn't need to, takes on compliance risk, and loses its customers' trust in a channel it is paying to automate.
- **The team building the agent** (startup or agency) loses renewals, burns engineering hours on manual QA, and is afraid to ship.

### 2.3 Why now

- Voice agent platforms (Twilio, Vapi, Retell, LiveKit, Pipecat, ElevenLabs and others) have made building an agent take an afternoon. Testing hasn't kept up.
- Voice agents are moving from pilots to revenue-critical workflows, where one failure costs money.
- Models and prompts change weekly, so regression testing has become a constant need instead of a release-time chore.
- LLM-driven callers can now hold an adaptive, real-time conversation, so believable simulated callers are finally cheap enough to run on every change.

## 3. Insight

> **A score tells you a call went badly; Heckle shows which claim was false, and proves it from the call.**

Most evaluation gives the conversation a score. Heckle **audits the agent's claims**. Heckle wrote the caller, so it knows the truth of every call: the name given, the time asked for, the correction made mid-call. From the recording it builds a call summary and a ledger of every claim the agent made ("you're booked for 3 PM", "transferring you now"), then checks each claim against what the caller actually said and what actually happened on the call. No integration is needed. Claims that only the agent's backend could prove are marked **Unverified**, never passed on trust. Backend evidence can be added later for full outcome verification.

The rest of the product follows from this:
- **Receipts, not scores:** every verdict points to the turn, the timestamp, the audio and the evidence.
- **Failures become tests:** a verified failure is the best test case there is, so saving it as a regression test takes one click.
- **Fixes are proven:** "Fixed" means the same caller, the same scenario and a passing receipt, not that someone believes it's fixed.

## 4. Vision, mission, goals

- **Vision:** every voice agent ships with a test suite, the way every web app does.
- **Mission:** make it boringly easy to know whether a voice agent is safe to ship.
- **Product goals (12 months):**
  1. **Time to first bug under 5 minutes** from sign-up, using only a phone number.
  2. **Trustworthy verdicts:** at least 90% agreement with human reviewers on pass/fail, measured on a labelled call set and published.
  3. **Every failure becomes a test:** at least 50% of confirmed failures are saved as regression tests.
  4. **Heckle runs on every release:** at least 40% of active teams run a suite before each agent change.
- **Hackathon goal (Twilio Voice AI Hackathon, due Jan 25, 2027):** show the full loop live in a 3-minute video: point at an agent → caller breaks it → receipt proves the false confirmation → save as test → fix → rerun → **Fix verified**.

## 5. Brand

### 5.1 Name

**Heckle** (recommended). In comedy, a heckler is the person who tests whether the performer can handle the unexpected. That is the product's job: the toughest caller your agent will ever meet, before a real one does. The name is short, a verb ("we heckled it before launch"), and memorable in a category full of abstract names (Hamming, Cekura, Roark, Coval, Bluejay).

Alternatives if the name or domain isn't available: **Crashtest** ("crash-test dummies for voice agents") or **Prankster**. Check the trademark and domain before committing.

### 5.2 Positioning statement

For teams shipping voice agents, **Heckle** is the testing platform that **audits every claim** your agent makes on a call. Unlike dashboards that score transcripts, Heckle knows the caller's truth, proves false confirmations from the recording itself, and turns every failure into a regression test.

### 5.3 Taglines

- **Primary:** *Get heckled before your customers do.*
- Supporting: *Receipts, not vibes.* · *Your agent said "booked." Was it?* · *Break it. Prove it. Fix it. Lock it.*

### 5.4 Voice and personality

- **Playful in the brand, serious about evidence.** Personas have names and attitude; verdicts are sober, cited and never exaggerated.
- **Engineer to engineer.** Short sentences, concrete numbers, no hype. Say "we couldn't verify this," never "AI-powered insights."
- **Honest by default.** "Inconclusive" and "unverified" are visible states, not hidden ones. A QA tool earns trust by admitting what it doesn't know.

### 5.5 Brand vocabulary (used across product, docs and marketing)

| Term | Meaning |
|---|---|
| **Heckler** | A simulated caller persona (e.g. *The Interrupter*, *The Mind-Changer*) |
| **Gauntlet** | A test suite, the set of hecklers and scenarios an agent must survive |
| **Run** | One execution of a gauntlet or scenario against an agent version |
| **Receipt** | The evidence behind a verdict: turn, timestamp, audio clip, system check |
| **Claim Check** | Checking every claim the agent makes ("you're booked for 3 PM") against the recording: what the caller really said and what really happened on the call |
| **Lock it** | Turn a failure into a permanent regression test |
| **Fix verified** | A locked test that failed before and now passes, with receipts for both |
| **Report card** | A shareable summary of an agent's results |

## 6. Customers

### 6.1 Beachhead ICP

**Small teams (1–15 engineers) shipping phone agents to paying customers**, specifically:
1. **Voice AI agencies** building agents for several SMB clients (clinics, home services, real estate, restaurants). The pain: every client change risks a broken agent and an angry client. They value report cards they can send clients and reusable gauntlets per vertical.
2. **Seed-stage voice AI startups** with one agent in production and weekly releases. The pain: fear of shipping, and no QA hire.

Why these segments: they decide fast, pay with a card, feel the pain weekly, and are easy to reach in the Twilio, Vapi, Retell, LiveKit and Pipecat communities.

### 6.2 Expansion

- Mid-market contact-center and CX teams replacing their IVR.
- Enterprise conversational AI teams (later: governance, retention, private deployment).
- **Multilingual markets** (India, LatAm, SEA), where code-switching, accents and noisy lines break agents tuned on clean American English. This is a natural second wedge, since incumbents focus on English-first US buyers.

### 6.3 Jobs to be done

| When I… | I want to… | So that… |
|---|---|---|
| change a prompt, model or voice | run my gauntlet in one action | I know nothing regressed |
| hear about a bad customer call | reproduce it as a test | I can fix it and prove it's fixed |
| hand an agent to a client | send a report card | the client trusts the launch |
| add a new flow | have hecklers generated for it | I don't write 30 test scripts by hand |

## 7. Competitive landscape

The category is real and funded. Heckle doesn't claim to be first; it claims a sharper loop and a more honest verdict.

| Company | Known for | Gap Heckle targets |
|---|---|---|
| **Hamming** (YC S24) | Large-scale simulated users, auto-generated scenarios, 50+ metrics, production monitoring; sales-led pricing | Heavyweight, enterprise-first; no self-serve price |
| **Bluejay** (YC, $4M seed) | "Digital humans" with varied accents, noise and emotion; parallel calls; monitoring | Simulation breadth, less about proving outcomes |
| **Roark** (YC W25) | Observability; replays production calls against new versions; turns real calls into tests | Production-first; needs your call traffic before it's useful |
| **Cekura** (YC F24) | Adaptive simulated callers, automated test generation, monitoring; low entry price | Closest competitor; Heckle has to win on evidence and fix verification |
| **Coval** and others | Simulation-first, methodology borrowed from autonomous vehicles | Broad evaluation; less developer-loop focus |

**Where Heckle is different:**
1. **Outcome verification (Claim Check)** as the headline, not one metric among hundreds.
2. **Phone number in, bug report out:** no SDK, works with any stack, useful before you have any production traffic.
3. **The fix loop is the product:** failure → lock → fix → *Fix verified*, with receipts on both sides.
4. **Honest verdicts:** inconclusive and unverified states, and published agreement with human reviewers. The "testing the testers" research shows evaluator accuracy is the category's open question.
5. **Hecklers with character:** memorable, shareable personas, including multilingual and code-switching callers, make testing feel less like a chore and spread through word of mouth.

**Risk to be honest about:** these features can be copied. The moat has to come from (a) the **failure library**, a growing, anonymised catalogue of how voice agents fail and which hecklers find each failure; (b) the habit of running Heckle before every release; and (c) agency report cards that put the brand in front of end clients.

## 8. Business model (hypotheses to validate)

Self-serve SaaS plus usage. Prices must cover telephony, speech, model and storage costs per test minute.

| Plan | Price (hypothesis) | For |
|---|---:|---|
| **Free** | $0 | 1 agent, ~30 test minutes/month, full receipts, Heckle watermark on report cards |
| **Pro** | ~$49/mo | Solo developers and startups: 3 agents, ~500 minutes, regression tests, release runs |
| **Agency** | ~$199/mo | Unlimited client projects, white-label report cards, shared heckler and gauntlet libraries |
| **Enterprise** | Custom | Governance, retention controls, private options, custom evaluators |

Extra minutes are sold in packs. Margin per minute is tracked as a top-line business metric from day one.

## 9. Go-to-market

1. **Launch with a stunt:** "Get heckled." A public page where a developer enters the number of an agent they own (ownership verified) and gets a free 3-call report card in minutes. Report cards are shareable, so they spread on their own.
2. **Developer communities:** Twilio, Vapi, Retell, LiveKit and Pipecat Discords and forums; Launch HN; Product Hunt; X demos showing real false confirmations being caught.
3. **Content that teaches:** a "Voice Agent Failure Atlas", the most common ways agents break and how to catch each one. It drives SEO and builds credibility.
4. **Agencies as a channel:** white-label report cards make every agency a distributor.
5. **Platform partnerships:** integration listings and tutorials with voice platforms (incumbents already have Twilio, AssemblyAI and Retell tutorials, so these partners clearly welcome QA tools).

**Funnel:** Visit → enter phone number → first report card → first failure locked → first *Fix verified* → paid.

## 10. Roadmap (scope only, no technical decisions)

- **Now: hackathon MVP (to Jan 25, 2027):** the complete loop, **English only**, for an agent reached by phone number: generated gauntlet, hecklers, receipts, call summary and Claim Check from the recording, lock, rerun, *Fix verified*, report card. The demo heckles real production agents (owned or with permission) and records it.
- **Next: developer product:** heckler library, gauntlet management, version comparison, release runs, a deeper report card, more evidence sources.
- **Then: continuous QA:** run on every change from the developer's workflow, scheduled runs, alerts, turning production calls into tests, the multilingual heckler pack (earlier if hackathon time allows), optional backend evidence for Claim Check.
- **Later: enterprise:** access control, audit and retention, vertical gauntlets (healthcare, finance, collections), custom evaluators.

## 11. Metrics

- **North Star: Fixes verified.** Failures that Heckle caught, the team fixed, and Heckle proved fixed. This counts real value delivered, not minutes burned or calls made.
- **Activation:** first report card with at least one actionable finding within 10 minutes of sign-up.
- **Engagement:** runs per active agent per week; share of releases preceded by a run.
- **Trust:** agreement with human reviewers; share of findings users dismiss as wrong (false positives).
- **Business:** free-to-paid conversion, MRR, net revenue retention, gross margin per test minute.

## 12. Risks

| Risk | Mitigation |
|---|---|
| Crowded, funded category | Win on one sharp promise (proven outcomes and fix verification), self-serve, and brand |
| Evaluator false positives destroy trust | Receipts on every verdict, inconclusive/unverified states, published agreement with humans |
| Simulated callers don't feel real | Adaptive personas; benchmark realism with human raters; real-audio traits (noise, accents, pauses) |
| Abuse: calling agents the user doesn't own | Owner permission required before any call; verification for owned numbers; rate limits; acceptable use policy |
| Recording-consent law when heckling real agents | Test only with the owner's written permission; the heckler announces a recorded test where required |
| Recording-only Claim Check can't prove backend actions | Say so openly with the Unverified state; a contradicted claim is still provable from the call alone; backend evidence comes later |
| Tests trigger real-world actions | Staging environments, synthetic identities, explicit confirmation before any production test |
| Cost per minute erodes margin | Duration caps, budgets per run, cost shown before running |
| Privacy of recordings | Retention controls, redaction, access control, deletion on request |
| Hackathon scope creep | One loop, one evidence source, one great demo; everything else goes to the roadmap |

## 13. Assumptions to validate

Demand for the category is already shown by funded competitors, so there is no separate interview phase before the hackathon. These are checked through the demo runs and early users instead.

1. Teams will pay for outcome-verified QA rather than manual testing or transcript scoring.
2. False confirmations are frequent and painful enough to lead the pitch.
3. "Phone number only" onboarding gives enough value before deeper integration.
4. Agencies will pay more for white-label report cards.
5. Adaptive simulated callers can run at a per-minute cost that supports ~$49/month plans.
6. Multilingual and code-switching testing is a pull, not a nice-to-have, in non-US markets.
