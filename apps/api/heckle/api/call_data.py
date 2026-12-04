"""Project recorded call evidence onto the public API schemas."""

from collections import defaultdict
from statistics import median
from typing import Any

from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from heckle.api import schemas as s
from heckle.core.config import Settings
from heckle.domain import models as m
from heckle.domain.repo import WorkspaceScopedRepository
from heckle.judge.analysis import (
    Citation,
    Turn,
    response_latencies,
    validate_receipt,
    verbatim_quote,
)
from heckle.judge.metrics import percentile
from heckle.storage import sign_audio

CONNECTION_FAILURES = {
    m.CallStatus.NO_ANSWER,
    m.CallStatus.VOICEMAIL,
    m.CallStatus.COULDNT_CONNECT,
    m.CallStatus.TIMED_OUT,
    m.CallStatus.CANCELLED,
    m.CallStatus.INTERRUPTED_BY_INFRA,
}


def signed_audio(settings: Settings | None, key: str | None) -> s.CallAudio | None:
    if settings is None or not key:
        return None
    signed = sign_audio(settings, key)
    return s.CallAudio(url=signed[0], expires_at=signed[1]) if signed else None


def audio_snippet(settings: Settings | None, raw: Any) -> s.AudioSnippet | None:
    if not isinstance(raw, dict):
        return None
    key, start, end = raw.get("key"), raw.get("start_ms"), raw.get("end_ms")
    if not isinstance(key, str) or not isinstance(start, int) or not isinstance(end, int):
        return None
    if not 0 <= start < end:
        return None
    audio = signed_audio(settings, key)
    if audio is None:
        return None
    return s.AudioSnippet(url=audio.url, start_ms=start, end_ms=end, expires_at=audio.expires_at)


def receipt_view(
    id: str,
    raw: dict[str, Any],
    turns: dict[str, Turn],
    *,
    validated: bool,
    settings: Settings | None,
) -> s.Receipt:
    evidence = []
    items = raw.get("evidence")
    for item in items if isinstance(items, list) else []:
        try:
            quote = s.EvidenceQuote.model_validate(item)
            turn = turns.get(quote.turn_id)
            quote.speaker = turn.speaker if turn else None
            quote.snippet = None
            evidence.append(quote)
        except ValidationError:
            validated = False
    valid = (
        validated
        and bool(evidence)
        and validate_receipt(
            [Citation(turn_id=q.turn_id, quote=q.quote, at_ms=q.offset_ms) for q in evidence],
            turns,
        )
    )
    snippet = None
    if valid:
        snippets = raw.get("snippets")
        for quote in evidence:
            if isinstance(snippets, dict):
                quote.snippet = audio_snippet(settings, snippets.get(quote.turn_id))
            snippet = snippet or quote.snippet
        snippet = snippet or audio_snippet(settings, raw.get("snippet"))
    return s.Receipt(
        id=raw.get("id") or f"rcp_{id.split('_', 1)[-1]}",
        number=raw.get("number"),
        evidence=evidence,
        snippet=snippet,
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
    return (await call_views(session, call.workspace_id, [call], settings))[0]


async def call_views(
    session: AsyncSession,
    workspace_id: str,
    calls: list[m.Call],
    settings: Settings | None = None,
) -> list[s.Call]:
    if not calls:
        return []
    ids = [call.id for call in calls]
    timelines = await WorkspaceScopedRepository(session, workspace_id, m.Timeline).list(
        m.Timeline.call_id.in_(ids),
    )
    by_call = {row.call_id: row for row in timelines}
    claims: dict[str, list[m.Claim]] = defaultdict(list)
    verdicts: dict[str, list[m.Verdict]] = defaultdict(list)
    for row in await WorkspaceScopedRepository(session, workspace_id, m.Claim).list(
        m.Claim.call_id.in_(ids)
    ):
        claims[row.call_id].append(row)
    for verdict in await WorkspaceScopedRepository(session, workspace_id, m.Verdict).list(
        m.Verdict.call_id.in_(ids)
    ):
        verdicts[verdict.call_id].append(verdict)
    return [
        project_call(call, by_call.get(call.id), claims[call.id], verdicts[call.id], settings)
        for call in calls
    ]


def project_call(
    call: m.Call,
    timeline: m.Timeline | None,
    claim_rows: list[m.Claim],
    verdict_rows: list[m.Verdict],
    settings: Settings | None,
) -> s.Call:
    turns = [s.TranscriptTurn.model_validate(turn) for turn in timeline.turns] if timeline else []
    by_id = {turn.id: Turn.model_validate(turn.model_dump()) for turn in turns}
    claims = []
    verdicts = []
    if call.status not in CONNECTION_FAILURES:
        for row in claim_rows:
            source = by_id.get(row.turn_id)
            receipt = receipt_view(
                row.id,
                row.receipt,
                by_id,
                validated=source is not None and source.speaker == "agent",
                settings=settings,
            )
            outcome = row.outcome if receipt.validated else m.ClaimOutcome.UNVERIFIED
            citation = next((q for q in receipt.evidence if q.turn_id == row.turn_id), None)
            quote = (
                verbatim_quote(
                    Citation(
                        turn_id=citation.turn_id, at_ms=citation.offset_ms, quote=citation.quote
                    ),
                    source,
                )
                if source and source.speaker == "agent" and citation
                else None
            )
            if quote is None:
                receipt.validated = False
                receipt.snippet = None
                for citation_item in receipt.evidence:
                    citation_item.snippet = None
                outcome = m.ClaimOutcome.UNVERIFIED
            claims.append(
                s.Claim(
                    id=row.id,
                    turn_id=row.turn_id,
                    text=quote or "",
                    summary=row.summary
                    if row.summary is not None
                    else (row.text if row.text != quote else None),
                    type=row.type,
                    outcome=outcome,
                    offset_ms=citation.offset_ms if citation and quote else 0,
                    reasoning=row.reasoning,
                    severity=m.Severity.HIGH if outcome == m.ClaimOutcome.CONTRADICTED else None,
                    receipt=receipt,
                )
            )
        for verdict in verdict_rows:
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
    measured_seconds = call.provider_duration_seconds
    if measured_seconds is None:
        measured_seconds = call.recording_duration_seconds
    duration = (
        measured_seconds * 1000
        if measured_seconds is not None
        else (
            max(0, round((call.ended_at - call.started_at).total_seconds() * 1000))
            if call.ended_at and call.started_at
            else None
        )
    )
    counts = s.ClaimCounts.model_validate(
        {
            outcome.value: sum(claim.outcome == outcome for claim in claims)
            for outcome in m.ClaimOutcome
        }
    )
    metrics = dict(timeline.metrics) if timeline else {}
    if metrics.get("evidence_timing") != "audio":
        lags = response_latencies(turns)
        for speaker in ("agent", "heckler"):
            samples = lags[speaker]
            metrics[f"{speaker}_latency_p50_ms"] = round(median(samples)) if samples else None
            metrics[f"{speaker}_latency_p95_ms"] = percentile(samples, 0.95)
        metrics.setdefault("latency_p50_ms", metrics["agent_latency_p50_ms"])
        metrics["latency_p95_ms"] = metrics["agent_latency_p95_ms"]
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
        actual_cost_cents=round(call.actual_cost * 100),
        summary=metrics.get("summary", ""),
        turns=turns,
        metrics=s.CallMetrics.model_validate(metrics),
        truth_ledger=[s.TruthChange.model_validate(item) for item in timeline.truth_ledger]
        if timeline
        else [],
        claims=claims,
        verdicts=verdicts,
    )
