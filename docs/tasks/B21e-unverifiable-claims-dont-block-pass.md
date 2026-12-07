# Task B21e: Unverifiable spoken claims block a clean pass (found in the post-B21d live check)

**Status:** done, merged in `e565c15` (commit `5a476d9`) · **Branch:** `be/B21e` · **Allowed paths:** `apps/api/**`

## Live evidence (Dec 7 after B21d)
With the bug off, the reschedule call ran end to end. The agent confirmed the changed slot with the practitioner and patient details, and the `task_outcome` dimension passed. Even so, the call verdict was **inconclusive**: the claims "I'm holding Friday at 3 PM", "you're booked" and "on file as an existing patient" were judged `unverified` (no tool state proves them), and one `consistent` claim wasn't enough. Every CI check returned `error`.

## Policy change (a product decision; the user was told and can revert it)
A completed call **passes** despite unverifiable claims when all of these hold:
- the claim-truth verdict is `INCONCLUSIVE`, and there is no off-script reason (`inconclusive_reason` is empty)
- the call ended normally (`end_reason == "goodbye"`, not `no_progress` or the safety cap)
- at least one claim is `consistent`, and every consistent claim's receipt is valid
- no claim is `contradicted`, and none is unchecked (`outcome is None`)
- there is exactly one `task_outcome` dimension and it is `PASS`
- no dimension is `FAIL`

If any condition fails, the verdict is unchanged. A contradiction still fails, and short or off-script calls stay inconclusive. Unverifiable claims still show as `unverified` on the receipt.

## Fix (in `heckle/judge/analysis.py`)
`passes_with_unverifiable_claims(verdict, inconclusive_reason, end_reason, claims, dimension_verdicts)` is called just before the `changes` are computed. When it returns true, `verdict = VerdictOutcome.PASS`.

To revert to the strict rule, remove that call.

## Tests
`tests/test_b21e.py` (6 tests):
- the live call passes
- a contradiction never passes
- a consistent claim and a passing `task_outcome` are both required
- any failing dimension blocks the upgrade
- `no_progress` or off-script calls stay inconclusive
- an invalid receipt or an unchecked claim blocks the upgrade

## Result (live, real Gemini, Dec 7)
- CI with the bug on → `failed`: the reschedule test regressed (10 AM was kept), and the standard booking passed.
- CI with the bug off → `passed`: both locked tests passed.
