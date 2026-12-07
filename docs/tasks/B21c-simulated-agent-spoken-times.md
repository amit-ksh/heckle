# Task B21c: The simulated agent can't understand spoken times (found in the post-B21b live check)

**Status:** done, merged in `6269b1a` (commit `c3d2102`) · **Branch:** `be/B21c` · **Allowed paths:** `apps/api/**`

## Live evidence (real Gemini caller, simulated T1 agent, Dec 7 after B21b)
B21b fixed the pacing: callers now run open, answer, change, read-back and close. But the simulated agent (`heckle/tools/fake_agent`) only understood digit times such as "3 PM". Live callers speak naturally ("two o'clock in the afternoon", "how about three?"), so the agent kept asking "What time would you like?" until the safety cap ended the call. Both CI calls came back inconclusive.

## Cause (in `heckle/tools/fake_agent/__init__.py`)
1. **The time parser only matched digits with am/pm.** It missed number words, "o'clock", "half past" and "quarter past/to", "noon", 24-hour times, bare hours ("at three"), and periods such as "in the afternoon".
2. **The agent looped.** With no parsed time it asked again every turn and never offered a slot.
3. **The read-back trigger was too broad.** Words like "confirm" in an ordinary sentence counted as a read-back request, so the agent said "You're booked" too early.

## Fix
- **Natural time parsing:**
  - Digits with am/pm, 24h, number words, "o'clock", "X in the morning/afternoon/evening", "noon", half and quarter past/to.
  - Bare hours: 1–6 mean PM, 7–11 mean AM, unless a period word says otherwise.
  - Period defaults when no hour is given: morning 10 AM, afternoon 2 PM, evening 5 PM.
  - Day ranges such as "from Thursday to Friday".
  - Greetings such as "good morning" are not times.
- **No loop:** the agent asks for a time once, then offers a default (2 PM). Repeating an offer says "Great, I'm holding {day} at {time} for you."
- **Read-back only on explicit request.** `_READBACK` matches only: repeat, read (it) back, recap, final booking or details, "what day and time am I booked".
- The deliberate `agent_bug` is unchanged: with it on, the agent confirms the original slot instead of the change.

## Tests
`tests/test_b21c.py` covers:
- a parametrized parser table, including "two o'clock in the afternoon", "half past two", "at nine", "Thursday afternoon" → no time, and "good morning…" → no time
- period defaults
- Elena with the bug off (the changed time is confirmed) and with the bug on (the original is confirmed)
- Marcus confirming Thursday at 2 PM in both modes
- read-back before any time was given (the default is booked)
- `test_agent_never_loops`

## Follow-up
During review, before the merge, two fixes were folded into the same commit:
- the broad "confirm" read-back trigger was narrowed
- a premature "You're booked" was removed; it had broken the core loop and the goal-only tests

After the merge, the live check found the issues fixed in B21d.
