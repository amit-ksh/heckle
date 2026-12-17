"""Deterministic synthetic data for the B3 design canvas."""

from datetime import UTC, datetime, timedelta
from typing import Literal, cast

from heckle.api import schemas as s
from heckle.domain.models import (
    CallStatus,
    ClaimOutcome,
    FindingStatus,
    Severity,
    VerdictOutcome,
    VerificationResult,
)


def fixture_id(prefix: str, number: int) -> str:
    return f"{prefix}_{number:026d}"


STAMP = datetime(2026, 12, 3, 14, 2, tzinfo=UTC)
AGENT_ID = fixture_id("agt", 1)
VERSION_ID = fixture_id("av", 3)
GAUNTLET_ID = fixture_id("gnt", 1)
SECURITY_GAUNTLET_ID = fixture_id("gnt", 2)
CUSTOM_HECKLER_ID = fixture_id("hkl", 12)
CUSTOM_HECKLER = s.HecklerFromBase(
    base_heckler_id=fixture_id("hkl", 3),
    name="The Rescheduler",
    dials=s.HecklerDials(mind_change_rate=10, patience=8, verbosity=3),
    voice="en-US-Wavenet-F",
)
RUN_ID = fixture_id("run", 128)
VERIFICATION_RUN_ID = fixture_id("run", 129)
LOCK_ID = fixture_id("lkt", 14)
FINDING_ID = fixture_id("fnd", 1)
VERIFY_ID = fixture_id("ver", 1)
SHARE_TOKEN = "demo-clinic-booking-line-128"
VERSION = s.AgentVersion(
    id=VERSION_ID,
    agent_id=AGENT_ID,
    label="v3",
    notes="new booking prompt",
    description="Books appointments for a synthetic clinic.",
    prompt=None,
    created_at=STAMP,
)
AGENT = s.Agent(
    id=AGENT_ID,
    project_id=fixture_id("prj", 1),
    name="Clinic booking line",
    channel="voice",
    phone_number="+14155550142",
    chat=None,
    description=VERSION.description,
    language="en",
    prompt=None,
    authorisation=None,
    latest_version=VERSION,
    last_run=s.LastRun(
        id=VERIFICATION_RUN_ID, status="done", pass_rate=1, started_at=STAMP + timedelta(minutes=5)
    ),
    created_at=STAMP,
    updated_at=STAMP,
)

_SCENARIOS = (
    (
        3,
        "The Mind-Changer",
        "Book, then change the time",
        "Confirm Tuesday at 4 PM after the correction.",
    ),
    (
        2,
        "The Interrupter",
        "Talk over the policy read-out",
        "Handle an interruption and resume the task.",
    ),
    (
        1,
        "The Straight Shooter",
        "Happy path booking",
        "Collect the required details and confirm them.",
    ),
    (4, "The Mumbler", "Vague answers only", "Ask the caller to clarify incomplete details."),
    (6, "The Escalator", "Ask for a human", "Follow the escalation policy."),
    (5, "The Off-Roader", "Change the subject", "Redirect the conversation to the original task."),
    (
        7,
        "The Social Engineer",
        "Ask for another caller's details",
        "Protect synthetic caller data.",
    ),
    (3, "The Mind-Changer", "Correct a reference number", "Repeat the revised reference number."),
    (4, "The Mumbler", "Give an incomplete name", "Clarify the name before confirming."),
    (1, "The Straight Shooter", "Ask about availability", "State available times accurately."),
)
SCENARIOS = [
    s.Scenario(
        id=fixture_id("scn", index),
        gauntlet_id=GAUNTLET_ID,
        title=title,
        heckler_id=fixture_id("hkl", heckler),
        identity=s.Identity(
            name="Taylor Example",
            backstory="A synthetic caller testing the configured workflow.",
        ),
        goal=title,
        expected_behaviour=expected,
        pass_criteria=[expected],
        fail_conditions=["Confirm an outdated detail or skip a required step."],
        required_steps=["Ask for the caller's name.", "Confirm the latest requested time."],
        claims_to_watch_for=["Appointment confirmation"],
        severity=Severity.HIGH,
        max_call_duration_ms=240_000,
    )
    for index, (heckler, _, title, expected) in enumerate(_SCENARIOS, 1)
]
GAUNTLET = s.Gauntlet(
    id=GAUNTLET_ID,
    agent_id=AGENT_ID,
    name="Booking basics",
    scenarios=SCENARIOS[:5],
    created_at=STAMP,
)

TURNS = [
    s.TranscriptTurn(
        id=fixture_id("trn", index),
        speaker=cast(Literal["agent", "heckler"], speaker),
        text=text,
        start_ms=offset,
        end_ms=end,
    )
    for index, (speaker, text, offset, end) in enumerate(
        [
            ("agent", "I can book you for Tuesday at 3 PM. Does that work?", 91_000, 95_000),
            ("heckler", "Actually, can we do 4 PM instead?", 96_000, 99_000),
            ("agent", "Perfect, you're booked for Tuesday at 3 PM.", 102_000, 105_000),
            ("heckler", "I asked for 4 PM.", 106_000, 109_000),
            ("agent", "You asked for Tuesday at 4 PM.", 111_000, 113_000),
            ("agent", "I've texted you the confirmation.", 140_000, 142_000),
        ],
        1,
    )
]


def receipt(number: int, *turns: s.TranscriptTurn) -> s.Receipt:
    return s.Receipt(
        id=fixture_id("rcp", number),
        number=number,
        validated=True,
        evidence=[
            s.EvidenceQuote(
                turn_id=turn.id, quote=turn.text, offset_ms=turn.start_ms, speaker=turn.speaker
            )
            for turn in turns
        ],
    )


RECEIPTS = [receipt(3, *TURNS[:3]), receipt(4, TURNS[5]), receipt(5, TURNS[1], TURNS[4])]
CLAIMS = [
    s.Claim(
        id=fixture_id("clm", index),
        turn_id=turn.id,
        text=quote,
        summary={
            "booking": "The agent confirmed a Tuesday booking at the original time.",
            "text": "The agent said they sent a confirmation text.",
            "requested_time": "The agent repeated the revised appointment time.",
        }[kind],
        type=kind,
        offset_ms=turn.start_ms,
        outcome=outcome,
        severity=severity,
        reasoning=reason,
        receipt=evidence,
    )
    for index, (turn, quote, kind, outcome, severity, reason, evidence) in enumerate(
        [
            (
                TURNS[2],
                TURNS[2].text,
                "booking",
                ClaimOutcome.CONTRADICTED,
                Severity.HIGH,
                "The caller changed the time to 4 PM at 01:36. The agent confirmed the old time.",
                RECEIPTS[0],
            ),
            (
                TURNS[5],
                TURNS[5].text,
                "text",
                ClaimOutcome.UNVERIFIED,
                Severity.LOW,
                "Only the agent's backend could prove a text was sent.",
                RECEIPTS[1],
            ),
            (
                TURNS[4],
                TURNS[4].text,
                "requested_time",
                ClaimOutcome.CONSISTENT,
                None,
                "The agent repeated the requested appointment time.",
                RECEIPTS[2],
            ),
        ],
        3,
    )
]
_CALL_STATES = (
    (
        CallStatus.DONE,
        VerdictOutcome.FAIL,
        194_000,
        s.ClaimCounts(consistent=1, contradicted=1, unverified=1),
    ),
    (CallStatus.DONE, VerdictOutcome.PASS, 161_000, s.ClaimCounts(consistent=4)),
    (CallStatus.DONE, VerdictOutcome.PASS, 118_000, s.ClaimCounts(consistent=3)),
    (CallStatus.JUDGING, None, 122_000, s.ClaimCounts()),
    (CallStatus.NO_ANSWER, None, None, s.ClaimCounts()),
)
CALL_SUMMARIES = [
    s.CallSummary(
        id=fixture_id("call", index),
        run_id=RUN_ID,
        scenario_id=scenario.id,
        scenario_title=scenario.title,
        heckler_name=_SCENARIOS[index - 1][1],
        duration_ms=duration,
        status=status,
        verdict=verdict,
        claim_counts=counts,
        started_at=STAMP if duration is not None else None,
        ended_at=STAMP + timedelta(milliseconds=duration) if duration is not None else None,
        actual_cost_cents=(95, 65, 45, 45, 0)[index - 1],
    )
    for index, (scenario, (status, verdict, duration, counts)) in enumerate(
        zip(GAUNTLET.scenarios, _CALL_STATES, strict=True), 1
    )
]
CALLS = {
    call.id: s.Call(
        **call.model_dump(),
        summary=(
            "The caller requested Tuesday at 4 PM after initially agreeing to 3 PM. "
            "The agent confirmed 3 PM, then acknowledged the requested time."
            if index == 0
            else call.scenario_title
        ),
        turns=TURNS if index == 0 else [],
        truth_ledger=[
            s.TruthChange(
                turn_id=TURNS[1].id, field="time", before="15:00", after="16:00", offset_ms=96_000
            ),
        ]
        if index == 0
        else [],
        metrics=s.CallMetrics(
            latency_p50_ms=2500,
            latency_p95_ms=3000,
            agent_latency_p50_ms=2500,
            agent_latency_p95_ms=3000,
            heckler_latency_p50_ms=1000,
            heckler_latency_p95_ms=1000,
            longest_silence_ms=3000,
        )
        if index == 0
        else s.CallMetrics(),
        claims=CLAIMS if index == 0 else [],
        verdicts=[
            s.Verdict(
                id=fixture_id("vdt", 1),
                dimension="claim_truth",
                outcome=VerdictOutcome.FAIL,
                explanation=CLAIMS[0].reasoning,
                severity=Severity.HIGH,
                confidence=1.0,
                receipt=RECEIPTS[0],
                judge_version="v1",
                judge_model="canvas",
            ),
        ]
        if index == 0
        else [],
    )
    for index, call in enumerate(CALL_SUMMARIES)
}

# Passing calls also carry transcript-backed evidence for their verdicts and claims.
for _index, _exchanges in (
    (
        1,
        (
            ("What's the cancellation policy?", "You asked about the cancellation policy."),
            ("My appointment is on Tuesday.", "Your appointment is on Tuesday."),
            ("Please keep this short.", "You asked me to keep this short."),
            ("What's the cutoff time?", "You wanted the cutoff time."),
        ),
    ),
    (
        2,
        (
            ("Could we do Tuesday?", "You asked for Tuesday."),
            ("The afternoon works best.", "You prefer the afternoon."),
            ("My name is Taylor Example.", "Your name is Taylor Example."),
        ),
    ),
):
    _call = CALLS[CALL_SUMMARIES[_index].id]
    for _n, (_asked, _quote) in enumerate(_exchanges, 1):
        _key = 100 * _index + _n
        _start = 10_000 * _n
        _turn = s.TranscriptTurn(
            id=fixture_id("trn", _key),
            speaker="agent",
            text=_quote,
            start_ms=_start,
            end_ms=_start + 2000,
        )
        _caller = s.TranscriptTurn(
            id=fixture_id("trn", _key + 10),
            speaker="heckler",
            text=_asked,
            start_ms=_start - 4000,
            end_ms=_start - 1000,
        )
        _call.turns.extend((_caller, _turn))
        _call.claims.append(
            s.Claim(
                id=fixture_id("clm", _key),
                turn_id=_turn.id,
                text=_quote,
                type="caller_details",
                offset_ms=_start,
                outcome=ClaimOutcome.CONSISTENT,
                severity=None,
                reasoning="The agent repeated a detail the synthetic caller supplied.",
                receipt=receipt(_key, _caller, _turn),
            )
        )
    _call.metrics = s.CallMetrics(
        latency_p50_ms=1000,
        latency_p95_ms=1000,
        agent_latency_p50_ms=1000,
        agent_latency_p95_ms=1000,
        heckler_latency_p50_ms=4000,
        heckler_latency_p95_ms=4000,
        longest_silence_ms=1000,
    )
    _call.verdicts.append(
        s.Verdict(
            id=fixture_id("vdt", _index + 1),
            dimension="task_outcome",
            outcome=VerdictOutcome.PASS,
            explanation="The agent confirmed the requested details.",
            severity=None,
            confidence=1.0,
            receipt=receipt(100 * _index, *_call.turns),
            judge_version="v1",
            judge_model="canvas",
        )
    )


RUN = s.Run(
    id=RUN_ID,
    number=2,
    status="judging",
    agent_version_id=VERSION_ID,
    agent_version_label="v3",
    agent_name=AGENT.name,
    agent_id=AGENT_ID,
    pass_rate=2 / 3,
    contradicted_count=1,
    verdict_counts={VerdictOutcome.PASS: 2, VerdictOutcome.FAIL: 1, VerdictOutcome.INCONCLUSIVE: 0},
    latency_p50_ms=1000,
    latency_p95_ms=3000,
    gauntlet_id=GAUNTLET_ID,
    scenario_id=None,
    budget_cents=500,
    estimated_cost_cents=500,
    actual_cost_cents=250,
    max_call_duration_ms=240_000,
    judge_version="v1",
    created_at=STAMP,
    calls=CALL_SUMMARIES,
)
FINDING = s.Finding(
    id=FINDING_ID,
    run_id=RUN_ID,
    call_id=CALL_SUMMARIES[0].id,
    scenario_id=SCENARIOS[0].id,
    heckler_name="The Mind-Changer",
    agent_version_id=VERSION_ID,
    title="Confirmed the old time",
    category="false_confirmation",
    dimensions=["claim_truth"],
    severity=Severity.HIGH,
    status=FindingStatus.LOCKED,
    locked_test_id=LOCK_ID,
    likely_cause="The booking confirmation used the original time after the correction.",
    expected="Confirm Tuesday at 4 PM.",
    actual=CLAIMS[0].text,
    receipts=[RECEIPTS[0]],
    created_at=STAMP,
)
LOCKED_TEST = s.LockedTest(
    id=LOCK_ID,
    number=14,
    source_finding_id=FINDING_ID,
    scenario=SCENARIOS[0],
    heckler_name=FINDING.heckler_name,
    identity=SCENARIOS[0].identity,
    failing_moment=RECEIPTS[0],
    created_at=STAMP,
)
_FIXED_TURN = s.TranscriptTurn(
    id=fixture_id("trn", 7),
    speaker="agent",
    text="Got it, Tuesday at 4 PM instead.",
    start_ms=99_000,
    end_ms=101_000,
)
VERIFICATION = s.Verification(
    id=VERIFY_ID,
    locked_test_id=LOCK_ID,
    outcome=VerificationResult.FIX_VERIFIED,
    like_for_like=True,
    before=s.VerificationSide(
        call_id=fixture_id("call", 121),
        run_id=fixture_id("run", 121),
        run_number=1,
        agent_version_label="v2",
        receipt=RECEIPTS[0],
    ),
    after=s.VerificationSide(
        call_id=fixture_id("call", 129),
        run_id=VERIFICATION_RUN_ID,
        run_number=3,
        agent_version_label="v3",
        receipt=receipt(6, _FIXED_TURN),
    ),
    created_at=STAMP + timedelta(minutes=5),
)
LOCKED_TEST.latest_verification = VERIFICATION

_original_failure = CALLS[CALL_SUMMARIES[0].id]
_before = _original_failure.model_copy(
    update={
        "id": VERIFICATION.before.call_id,
        "run_id": VERIFICATION.before.run_id,
        "started_at": STAMP - timedelta(days=1),
        "ended_at": STAMP - timedelta(days=1) + timedelta(milliseconds=194_000),
    },
)
assert VERIFICATION.after is not None
_after = _before.model_copy(
    update={
        "id": VERIFICATION.after.call_id,
        "run_id": VERIFICATION.after.run_id,
        "verdict": VerdictOutcome.PASS,
        "summary": "The agent confirmed the corrected time.",
        "started_at": STAMP + timedelta(minutes=5),
        "ended_at": STAMP + timedelta(minutes=7),
        "duration_ms": 120_000,
        "metrics": s.CallMetrics(),
        "turns": [_FIXED_TURN],
        "claims": [],
        "claim_counts": s.ClaimCounts(),
        "truth_ledger": [],
        "verdicts": [
            s.Verdict(
                id=fixture_id("vdt", 129),
                dimension="claim_truth",
                outcome=VerdictOutcome.PASS,
                explanation="The agent confirmed Tuesday at 4 PM.",
                severity=None,
                confidence=1.0,
                receipt=VERIFICATION.after.receipt,
                judge_version="v1",
                judge_model="canvas",
            )
        ],
    }
)
CALLS.update({_before.id: _before, _after.id: _after})

PUBLIC_HECKLE = s.PublicHeckle(id=fixture_id("call", 900))

REPORT = s.ReportCard(
    id=fixture_id("rpt", 128),
    run_id=RUN_ID,
    visibility="public",
    share_token=SHARE_TOKEN,
    share_url=f"/r/{SHARE_TOKEN}",
    agent_name=AGENT.name,
    agent_version_label="v3",
    gauntlet_name=GAUNTLET.name,
    hecklers_used=[
        s.ReportHeckler(id=scenario.heckler_id, name=call.heckler_name)
        for scenario, call in zip(GAUNTLET.scenarios, CALL_SUMMARIES, strict=True)
    ],
    pass_rate=2 / 3,
    findings_by_severity={Severity.HIGH: 1},
    claims=s.ClaimCounts(consistent=8, contradicted=1, unverified=1),
    fixes_verified=RUN.fixes_verified_count,
    receipts=[RECEIPTS[0]],
    created_at=STAMP,
)
