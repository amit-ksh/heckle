# Heckle Documentation Pack

**Product:** Heckle: AI callers that break your voice agent, with receipts
**Tagline:** Get heckled before your customers do.
**Version:** 2.0 (replaces EchoQA v1.0)
**Updated:** December 3, 2026
**Target:** Twilio Voice AI Hackathon, Track 1: The Voice AI Agent. Deadline Jan 25, 2027, 5:00 PM PT.

## Documents

| # | Document | Status |
|---|---|---|
| 01 | `01_Business_Requirements_Document.md`: pitch, problem, insight, brand, customers, competition, business model, GTM, metrics, risks | **v2.0 current** |
| 02 | `02_Product_Requirements_Document.md`: core loop, goals, users, functional requirements, business rules, MVP scope | **v2.0 current** |
| 07 | `07_Implementation_Plan.md`: who builds what (Codex backend, Sonnet frontend, Opus lead), repo layout, stack, milestones M0–M5, backend tasks B0–B15, frontend tasks F0–F11, workflow, accounts | **v1.0 current** |
| 06 | `06_Proof_of_Concept_Plan.md`: questions, target agents, experiments with pass criteria, day plan (Dec 8–12), risks, tasks | **v1.0 current** |
| 05 | `05_Competitive_Comparison.md`: feature and positioning table vs Hamming, Bluejay, Roark, Cekura, Coval | **v1.0 current** |
| 03 | `03_UX_Specification.md` | **Outdated (EchoQA v1).** To be redone after the plan is approved |
| 04 | `04_System_Architecture.md`: stack, components, call lifecycle, Claim Check pipeline, data model, scalability, security, PoC + build order. Diagram: `images/heckle-architecture.png` | **v2.0 proposed** |

## Product in one line

Heckle points AI callers at a voice agent's phone number, finds the conversations it fails, **proves** what went wrong by checking every claim the agent made against the call recording, and turns every failure into a regression test until it shows **Fix verified**.

**Loop:** Point → Heckle → Receipt → Lock → Fix → Verify

## Review of v1 (EchoQA) and what changed

Benchmarked against Hamming (YC S24), Bluejay (YC), Roark (YC W25), Cekura (YC F24) and the wider 2026 voice-QA market.

| v1 issue | Why it mattered | v2 change |
|---|---|---|
| Generic name and tagline ("EchoQA", "Voice AI QA") | Forgettable in a category of funded YC companies | Renamed **Heckle**, with a full brand vocabulary (hecklers, gauntlet, receipts, Lock it, Fix verified) |
| Feature list matched incumbents (simulation, eval, monitoring, analytics) | No reason to choose it over Cekura or Hamming | One sharp thesis: **grade outcomes, not transcripts**. Claim Check (false-confirmation detection) promoted from a footnote rule to the headline feature |
| The "evidence rule" was buried in business rules | It's the most defensible insight in the plan | It is now the product's core insight (BRD §3) and a P0 feature (PRD §5.6) |
| Failure → regression loop was present but generic | Roark already turns calls into tests | Loop reframed around **proof**: before and after receipts, Fix verified, honest about adaptive reruns |
| Problem statement was a list of challenges | Read like a spec, not a pitch | Sharpened into a "hair on fire" story: the agent says "booked" and nothing was booked |
| Broad ICP (startups, agencies, devs, enterprise) | Unfocused GTM | Beachhead: **small teams and agencies shipping phone agents**; multilingual markets as the second wedge |
| North Star "failures caught" | Rewards finding noise | North Star: **Fixes verified**, real value delivered |
| No trust strategy for the evaluator | Category's open question is evaluator accuracy | Receipts on every verdict, Inconclusive/Unverified states, published human-agreement target |
| No abuse safeguards on outbound calling | A tool that calls numbers can be abused | Phone ownership verification is a P0 business rule |
| Pricing undercut by competitors and not tied to the persona | Weak story | Free / Pro / **Agency** (white-label report cards) / Enterprise; agencies become a distribution channel |
| No hackathon fit check | First round is pass/fail on theme and Twilio API use | Hecklers are Twilio voice agents doing real QA work (Track 1); "Get heckled" link and a demo agent for judges; 3-minute demo script baked into success criteria |
| 03 UX and 04 architecture written before the product was settled | Locks in decisions too early | Marked outdated; to be redone after this plan is approved |

## Next steps

**Decided Dec 3, 2026:** name and positioning approved · Claim Check uses the call recording and conversation summary · the demo heckles real production agents and records it · English only for the MVP · no interview phase.

1. Register on Devpost and request the Twilio promo code (none processed Dec 23 – Jan 4).
2. Line up the demo agents (owned or with written permission), including one we can change for Fix verified.
3. Technical proof of concept: a live, adaptive heckler call against a real agent over Twilio, recorded.
4. Then: system architecture and technical decisions → UX and frontend design.

## Document status

These are planning documents, not claims that features exist. Pricing, market and competitor details are hypotheses drawn from public profiles and third-party comparisons; verify them before external use.
