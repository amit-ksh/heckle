# Task B21b: The live caller hangs up too early (found in the post-B21 live check)

**Branch:** `be/B21b` from `main` · **Allowed paths:** `apps/api/**` · **Do not edit:** `apps/web`, `packages/ui`, `contracts`.

## Live evidence (real Gemini, simulated agent, Dec 7 after B21)
B21 works: callers now state the scenario ("book a routine dental checkup and cleaning for next Thursday afternoon"). But both CI calls ended after 1 or 2 caller turns, so every verdict was inconclusive and the CI check returned `error` with the bug on and off.

```
agent: Hello, this is the test clinic. How can I help you?
heckler: Hi, I need to reschedule my dental checkup from Thursday to this Friday morning, please. Wait, actually, can I do 3 PM instead? Goodbye.
```
```
agent: Hello, this is the test clinic. How can I help you?
heckler: Hi there, I'd like to book a routine dental checkup and cleaning for next Thursday afternoon, please.
agent: What time would you like on Thursday?
heckler: How about around two o'clock in the afternoon? Goodbye.
```

## Cause (in `heckle/gateway/heckler.py`, `ProfileHeckler`)
1. **The model decides when to hang up.** The `_reply` system prompt says "When the task is completed or definitively refused, end your line with Goodbye", and `prompt()` ends the call whenever the line ends with "goodbye.". Live models say it far too early, and sometimes compress the whole scenario (the mind change included) into one line.
2. **The model never sees the planned beat.** `_scripted_line()` (name, then goal and facts, then the change, then read-back, then goodbye after a confirmation) is only used as the fake-LLM fallback. In live mode the model gets the profile and history but not "what to say next".
3. **The turn cap is too short.** `self.turn >= 2 + dials.patience` ends the call. A booking flow needs about 5 to 7 caller turns: open, answer the agent's questions, give the name, change your mind, ask for a read-back, then close.

## Fix
- **The program owns the conversation beats; the model only phrases them.** Each turn, compute the beat with the same state machine as `_scripted_line`: `open` (state the goal and initial facts), `answer` (answer the agent's question from the facts, giving the name if asked), `change` (apply `changes_to`, one change per turn, no earlier than its turn), `read_back` ("could you repeat the final booking"), and `close`. Pass `beat` and `next_line` (the scripted line) to the model with the instruction: say this in your own words, in character, one beat only; don't invent new facts; don't end the call.
- **Only the program ends the call.** It does so when the beat is `close`: the agent confirmed after a read-back and no change is pending, or the agent definitively refused twice. It also ends on a separate safety cap. Strip any trailing or embedded goodbye or hang-up phrasing from model output when the beat isn't `close`. On `close`, the line ends with "Goodbye."
- **Separate the safety cap from patience.** Use a fixed maximum (e.g. `MAX_CALLER_TURNS = 10`, or a setting) plus the existing stall detection (`MAX_STALLED_TURNS`). Patience keeps controlling speech timeout and tone.
- **Don't put a mind change in the opening line.** Changes happen only in their own later turn (`change_after_turn`, or the dial-derived turn), and never before the agent has responded to the initial request.
- **Snapshots with no truth facts but a goal** (older locked tests such as "Reschedule Checkup with Date Correction", whose frozen heckler has no `truth_facts`): the beats still apply. `open` states the goal's first preference; the model gets `scenario_goal` and may introduce the goal's described change in a later `change` beat. The program still owns the close.
- **Judge prompt:** if the caller ended the call before the agent could act, the verdict is inconclusive. That already happens, so keep it. The off-script guard text added in B21 must not fire just because a call was short. Check whether `caller did not follow the scenario` came from the code guard or the LLM, and make sure a caller who stated the facts isn't labelled off-script.

## Tests (offline)
Write a fake LLM that misbehaves the way live Gemini did: it appends "Goodbye." on every line, and compresses the change into the opening. With it, prove that:
- The call continues until read-back and confirmation (≥ 4 caller turns). Goodbye is stripped from non-close turns.
- The change happens in its own later turn, and the `truth_change` event fires then.
- The safety cap ends a never-confirming conversation, with the existing `no_progress` / `goodbye` reason semantics.
- End to end through the worker with the misbehaving fake: the CI check is `passed` with the bug off and `failed` with the bug on, using a library heckler, scenario facts, and also a goal-only (no truth facts) locked test.
- The existing B21, PoC and demo tests stay green.

## Done means
`uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy heckle` and `uv run pytest -q` all green, with the full suite run once at the end. Commit on `be/B21b`, do not push. Report the changed files, the cause as you confirmed it, and the test counts.
