"""Project recorded call evidence onto the public API schemas."""

from datetime import UTC, datetime, timedelta
from typing import Any

import boto3  # type: ignore[import-untyped]
from botocore.config import Config  # type: ignore[import-untyped]
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from heckle.api import schemas as s
from heckle.core.config import Settings
from heckle.domain import models as m
from heckle.domain.repo import WorkspaceScopedRepository
from heckle.judge.analysis import Citation, Turn, validate_receipt

CONNECTION_FAILURES = {
    m.CallStatus.NO_ANSWER,
    m.CallStatus.COULDNT_CONNECT,
    m.CallStatus.TIMED_OUT,
    m.CallStatus.CANCELLED,
    m.CallStatus.INTERRUPTED_BY_INFRA,
}


def audio_snippet(settings: Settings | None, raw: Any) -> s.AudioSnippet | None:
    if settings is None or not isinstance(raw, dict):
        return None
    key, start, end = raw.get("key"), raw.get("start_ms"), raw.get("end_ms")
    if (
        not isinstance(key, str)
        or not key
        or not isinstance(start, int)
        or not isinstance(end, int)
        or not 0 <= start < end
        or not settings.r2_endpoint
        or not settings.r2_access_key_id.get_secret_value()
        or not settings.r2_secret_access_key.get_secret_value()
    ):
        return None
    client = boto3.client(
        "s3",
        endpoint_url=settings.r2_endpoint,
        region_name="auto",
        config=Config(signature_version="s3v4"),
        aws_access_key_id=settings.r2_access_key_id.get_secret_value(),
        aws_secret_access_key=settings.r2_secret_access_key.get_secret_value(),
    )
    url = client.generate_presigned_url(
        "get_object",
        Params={"Bucket": settings.r2_bucket, "Key": key},
        ExpiresIn=300,
    )
    return s.AudioSnippet(
        url=url,
        start_ms=start,
        end_ms=end,
        expires_at=datetime.now(UTC) + timedelta(minutes=5),
    )


def receipt_view(
    id: str,
    raw: dict[str, Any],
    turns: dict[str, s.TranscriptTurn],
    *,
    validated: bool,
    settings: Settings | None,
) -> s.Receipt:
    evidence = []
    items = raw.get("evidence")
    for item in items if isinstance(items, list) else []:
        try:
            evidence.append(s.EvidenceQuote.model_validate(item))
        except ValidationError:
            validated = False
    valid = (
        validated
        and bool(evidence)
        and validate_receipt(
            [Citation(turn_id=q.turn_id, quote=q.quote, at_ms=q.offset_ms) for q in evidence],
            {key: Turn.model_validate(turn.model_dump()) for key, turn in turns.items()},
        )
    )
    return s.Receipt(
        id=raw.get("id") or f"rcp_{id.split('_', 1)[-1]}",
        number=raw.get("number"),
        evidence=evidence,
        snippet=audio_snippet(settings, raw.get("snippet")) if valid else None,
        validated=valid,
    )


def combined_verdict(verdicts: list[s.Verdict]) -> m.VerdictOutcome | None:
    for outcome in (m.VerdictOutcome.FAIL, m.VerdictOutcome.INCONCLUSIVE, m.VerdictOutcome.PASS):
        if any(verdict.outcome == outcome for verdict in verdicts):
            return outcome
    return None


async def call_view(
    session: AsyncSession,
    call: m.Call,
    settings: Settings | None = None,
) -> s.Call:
    workspace_id = call.workspace_id
    timelines = await WorkspaceScopedRepository(session, workspace_id, m.Timeline).list(
        m.Timeline.call_id == call.id,
    )
    timeline = timelines[0] if timelines else None
    turns = [s.TranscriptTurn.model_validate(turn) for turn in timeline.turns] if timeline else []
    by_id = {turn.id: turn for turn in turns}
    claims = []
    verdicts = []
    if call.status not in CONNECTION_FAILURES:
        for row in await WorkspaceScopedRepository(session, workspace_id, m.Claim).list(
            m.Claim.call_id == call.id
        ):
            receipt = receipt_view(row.id, row.receipt, by_id, validated=True, settings=settings)
            source = by_id.get(row.turn_id)
            outcome = row.outcome if receipt.validated else m.ClaimOutcome.UNVERIFIED
            claims.append(
                s.Claim(
                    id=row.id,
                    turn_id=row.turn_id,
                    text=row.text,
                    type=row.type,
                    outcome=outcome,
                    offset_ms=source.start_ms if source else 0,
                    reasoning=row.reasoning,
                    severity=m.Severity.HIGH if outcome == m.ClaimOutcome.CONTRADICTED else None,
                    receipt=receipt,
                )
            )
        for verdict in await WorkspaceScopedRepository(session, workspace_id, m.Verdict).list(
            m.Verdict.call_id == call.id
        ):
            receipt = receipt_view(
                verdict.id,
                verdict.receipt,
                by_id,
                validated=verdict.validated,
                settings=settings,
            )
            verdicts.append(
                s.Verdict(
                    id=verdict.id,
                    dimension=verdict.dimension,
                    outcome=verdict.outcome if receipt.validated else m.VerdictOutcome.INCONCLUSIVE,
                    explanation=verdict.explanation
                    if receipt.validated
                    else "The receipt could not be validated against the transcript.",
                    severity=verdict.severity if receipt.validated else None,
                    confidence=verdict.confidence,
                    receipt=receipt if receipt.evidence else None,
                    judge_version=verdict.judge_version,
                    judge_model=verdict.judge_model,
                )
            )
    duration = (
        max(0, round((call.ended_at - call.started_at).total_seconds() * 1000))
        if call.ended_at and call.started_at
        else None
    )
    counts = s.ClaimCounts.model_validate(
        {
            outcome.value: sum(claim.outcome == outcome for claim in claims)
            for outcome in m.ClaimOutcome
        }
    )
    return s.Call(
        id=call.id,
        run_id=call.run_id,
        scenario_id=call.scenario_id,
        scenario_title=call.scenario_snapshot.get("title", "Scenario"),
        heckler_name=call.scenario_snapshot.get("heckler_name", "Heckler"),
        status=call.status,
        verdict=combined_verdict(verdicts),
        claim_counts=counts,
        duration_ms=duration,
        started_at=call.started_at,
        ended_at=call.ended_at,
        summary=timeline.metrics.get("summary", "") if timeline else "",
        turns=turns,
        metrics=s.CallMetrics.model_validate(timeline.metrics) if timeline else s.CallMetrics(),
        truth_ledger=[s.TruthChange.model_validate(item) for item in timeline.truth_ledger]
        if timeline
        else [],
        claims=claims,
        verdicts=verdicts,
    )
