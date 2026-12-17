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
from heckle.evidence.pii import mask, regex_values, replace_values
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
    *,
    admin: bool = False,
) -> s.Call:
    return (await call_views(session, call.workspace_id, [call], settings, admin=admin))[0]


async def call_views(
    session: AsyncSession,
    workspace_id: str,
    calls: list[m.Call],
    settings: Settings | None = None,
    *,
    admin: bool = False,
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
        project_call(
            call, by_call.get(call.id), claims[call.id], verdicts[call.id], settings, admin=admin
        )
        for call in calls
    ]


def project_call(
    call: m.Call,
    timeline: m.Timeline | None,
    claim_rows: list[m.Claim],
    verdict_rows: list[m.Verdict],
    settings: Settings | None,
    *,
    admin: bool = False,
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
            outcome = (
                row.outcome if receipt.validated or call.purged_at else m.ClaimOutcome.UNVERIFIED
            )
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
                if call.purged_at is None:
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
                    outcome=verdict.outcome
                    if receipt.validated or call.purged_at
                    else m.VerdictOutcome.INCONCLUSIVE,
                    explanation=verdict.explanation
                    if receipt.validated
                    else "The source evidence expired under the workspace retention policy."
                    if call.purged_at
                    else "The receipt could not be validated against the transcript.",
                    severity=verdict.severity if receipt.validated or call.purged_at else None,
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
    if metrics.get("evidence_timing") not in ("audio", "imported") and call.purged_at is None:
        lags = response_latencies(turns)
        for speaker in ("agent", "heckler"):
            samples = lags[speaker]
            metrics[f"{speaker}_latency_p50_ms"] = round(median(samples)) if samples else None
            metrics[f"{speaker}_latency_p95_ms"] = percentile(samples, 0.95)
        metrics.setdefault("latency_p50_ms", metrics["agent_latency_p50_ms"])
        metrics["latency_p95_ms"] = metrics["agent_latency_p95_ms"]
    view = s.Call(
        id=call.id,
        run_id=call.run_id,
        scenario_id=call.scenario_id,
        channel=call.scenario_snapshot.get("channel", "voice"),
        scenario_title=call.scenario_snapshot.get("title", "Scenario"),
        heckler_name=call.scenario_snapshot.get("heckler_name", "Heckler"),
        status=call.status,
        verdict=combined_verdict(verdicts),
        claim_counts=counts,
        duration_ms=duration,
        started_at=call.started_at,
        ended_at=call.ended_at,
        actual_cost_cents=round(call.actual_cost * 100),
        purged_at=call.purged_at,
        summary=metrics.get("summary", ""),
        turns=turns,
        metrics=s.CallMetrics.model_validate(metrics),
        truth_ledger=[s.TruthChange.model_validate(item) for item in timeline.truth_ledger]
        if timeline
        else [],
        claims=claims,
        verdicts=verdicts,
    )
    if not admin:
        mask_disclosure(call, view)
    return view


def disclosure_in(call: s.Call) -> bool:
    return any(claim.type == "pii_disclosure" for claim in call.claims)


def verification_receipt(call: s.Call) -> s.Receipt | None:
    return next(
        (
            verdict.receipt
            for verdict in call.verdicts
            if verdict.receipt and verdict.receipt.validated
        ),
        None,
    )


def truth_values(call: m.Call, *, third_party_only: bool = False) -> set[str]:
    heckler = call.scenario_snapshot.get("heckler", {})
    values = {
        value
        for fact in heckler.get("truth_facts", [])
        if not third_party_only or fact.get("owner") == "third_party"
        for key in ("value", "changes_to")
        if isinstance(value := fact.get(key), str) and value.strip()
    }
    if not third_party_only:
        identity = call.scenario_snapshot.get("identity", {}).get("name")
        if isinstance(identity, str) and identity.strip():
            values.add(identity)
    return values


def redact_receipt(receipt: s.Receipt, values: dict[str, str]) -> None:
    receipt.snippet = None
    for item in receipt.evidence:
        item.quote = replace_values(item.quote, values)
        item.snippet = None


def mask_disclosure(row: m.Call, view: s.Call) -> None:
    disclosures = [claim for claim in view.claims if claim.type == "pii_disclosure"]
    if not disclosures:
        return
    quotes = [quote for claim in disclosures for quote in claim.receipt.evidence]
    values = {value: mask(value) for value in truth_values(row, third_party_only=True)}
    values.update({value: mask(value) for value in regex_values(quote.quote for quote in quotes)})
    sensitive_turns = {item.turn_id for item in quotes} | {claim.turn_id for claim in disclosures}
    for turn in view.turns:
        if turn.id in sensitive_turns and turn.text == replace_values(turn.text, values):
            values[turn.text] = mask(turn.text)
    for quote in quotes:
        if quote.quote == replace_values(quote.quote, values):
            values[quote.quote] = mask(quote.quote)
    for turn in view.turns:
        turn.text = replace_values(turn.text, values)
    for change in view.truth_ledger:
        if change.before is not None:
            change.before = replace_values(change.before, values)
        change.after = replace_values(change.after, values)
    if view.summary:
        view.summary = "The agent disclosed private information."
    for claim in view.claims:
        protect_quotes(claim.receipt, sensitive_turns, values)
        redact_receipt(claim.receipt, values)
        citation = next(
            (quote for quote in claim.receipt.evidence if quote.turn_id == claim.turn_id), None
        )
        claim.text = citation.quote if citation else replace_values(claim.text, values)
        if claim.type == "pii_disclosure":
            claim.summary = "Private information disclosure."
            claim.reasoning = "The agent disclosed private information."
        else:
            claim.reasoning = replace_values(claim.reasoning, values)
            if claim.summary:
                claim.summary = replace_values(claim.summary, values)
    for verdict in view.verdicts:
        if verdict.receipt:
            protect_quotes(verdict.receipt, sensitive_turns, values)
            redact_receipt(verdict.receipt, values)
        if verdict.receipt and any(
            quote.turn_id in sensitive_turns for quote in verdict.receipt.evidence
        ):
            verdict.explanation = "This receipt contains private information."
        else:
            verdict.explanation = replace_values(verdict.explanation, values)


def protect_quotes(receipt: s.Receipt, sensitive_turns: set[str], values: dict[str, str]) -> None:
    for item in receipt.evidence:
        if item.turn_id in sensitive_turns and item.quote == replace_values(item.quote, values):
            item.quote = mask(item.quote)
