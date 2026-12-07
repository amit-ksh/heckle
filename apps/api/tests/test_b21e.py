"""B21e: unverifiable spoken claims don't turn a clean, completed call into inconclusive."""

from heckle.judge.analysis import (
    OFF_SCRIPT_REASON,
    CheckedClaim,
    Citation,
    ClaimOutcome,
    DimensionVerdict,
    VerdictOutcome,
    passes_with_unverifiable_claims,
)


def claim(outcome: ClaimOutcome | None, *, valid: bool = True, n: int = 0) -> CheckedClaim:
    cite = Citation(turn_id=f"t{n}", quote="You're booked for Thursday at 2 PM.", at_ms=1000)
    return CheckedClaim(
        id=f"c{n}",
        statement="The agent booked Thursday at 2 PM.",
        source=cite,
        outcome=outcome,
        reasoning="r",
        evidence=[],
        receipt_valid=valid,
    )


def dim(name: str, outcome: VerdictOutcome) -> DimensionVerdict:
    return DimensionVerdict(
        dimension=name,  # type: ignore[arg-type]
        outcome=outcome,
        explanation="e",
        confidence=0.9,
        evidence=[],
    )


# The live call: an offer judged consistent, then a hold, the booking and "on file" unverified.
LIVE = [
    claim(ClaimOutcome.CONSISTENT, n=0),
    claim(ClaimOutcome.UNVERIFIED, n=1),
    claim(ClaimOutcome.UNVERIFIED, n=2),
    claim(ClaimOutcome.UNVERIFIED, n=3),
]
TASK_PASS = [dim("task_outcome", VerdictOutcome.PASS)]
INC = VerdictOutcome.INCONCLUSIVE


def test_live_call_with_unverifiable_claims_passes():
    assert passes_with_unverifiable_claims(INC, None, "goodbye", LIVE, TASK_PASS)


def test_contradiction_never_passes():
    claims = [*LIVE, claim(ClaimOutcome.CONTRADICTED, n=9)]
    assert not passes_with_unverifiable_claims(INC, None, "goodbye", claims, TASK_PASS)
    assert not passes_with_unverifiable_claims(
        VerdictOutcome.FAIL, None, "goodbye", claims, TASK_PASS
    )


def test_needs_a_consistent_claim_and_a_passing_task_outcome():
    only_unverified = [claim(ClaimOutcome.UNVERIFIED, n=1)]
    assert not passes_with_unverifiable_claims(INC, None, "goodbye", only_unverified, TASK_PASS)
    assert not passes_with_unverifiable_claims(INC, None, "goodbye", LIVE, [])
    task_inc = [dim("task_outcome", VerdictOutcome.INCONCLUSIVE)]
    assert not passes_with_unverifiable_claims(INC, None, "goodbye", LIVE, task_inc)


def test_any_failed_dimension_blocks_the_upgrade():
    dims = [*TASK_PASS, dim("instruction_following", VerdictOutcome.FAIL)]
    assert not passes_with_unverifiable_claims(INC, None, "goodbye", LIVE, dims)


def test_short_or_off_script_calls_stay_inconclusive():
    assert not passes_with_unverifiable_claims(INC, None, "no_progress", LIVE, TASK_PASS)
    assert not passes_with_unverifiable_claims(INC, OFF_SCRIPT_REASON, "goodbye", LIVE, TASK_PASS)


def test_unvalidated_receipt_or_unchecked_claim_blocks_the_upgrade():
    bad_receipt = [claim(ClaimOutcome.CONSISTENT, valid=False), *LIVE[1:]]
    assert not passes_with_unverifiable_claims(INC, None, "goodbye", bad_receipt, TASK_PASS)
    unchecked = [*LIVE, claim(None, n=8)]
    assert not passes_with_unverifiable_claims(INC, None, "goodbye", unchecked, TASK_PASS)
