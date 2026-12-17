"""Validate persisted call evidence and append its analysis."""

import asyncio
import wave
from datetime import UTC, datetime, timedelta
from pathlib import PurePosixPath
from statistics import median
from typing import Any

import structlog
from arq import Retry
from arq.connections import ArqRedis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from heckle.api import schemas as s
from heckle.api.call_data import call_view
from heckle.core.config import Settings
from heckle.core.logging import timing
from heckle.domain import models as m
from heckle.domain.repo import CallRepository, RunRepository, WorkspaceScopedRepository
from heckle.evidence.audio import SNIPPET_PAD_MS, Recording, align_turns, read_wav
from heckle.gateway.events import Event
from heckle.judge.analysis import (
    AudioSpan,
    Citation,
    Result,
    Turn,
    analyse_events,
    ordered_evidence,
    transcript_turns,
)
from heckle.llm import FakeLLMClient, LLMClient
from heckle.llm.usage import TokenUsage, collect_usage
from heckle.storage import get_audio, put_audio
from heckle.tools.relay_simulator import ScriptedJudge
from heckle.workers.costs import record_costs
from heckle.workers.errors import JobError
from heckle.workers.orchestrator import consume_events
from heckle.workers.recordings import recording_metrics
from heckle.workers.status import set_status

log = structlog.get_logger(__name__)


def receipt(citations: list[Citation], snippets: dict[str, dict[str, Any]]) -> dict[str, Any]:
    ordered = ordered_evidence(citations)
    selected = {c.turn_id: snippets[c.turn_id] for c in ordered if c.turn_id in snippets}
    return (
        {
            "evidence": [
                {"turn_id": c.turn_id, "quote": c.quote, "offset_ms": c.at_ms} for c in ordered
            ]
        }
        | ({"snippets": selected} if selected else {})
        if citations
        else {}
    )


def recording_alignment(
    events: list[Event], turns: list[Turn], metrics: dict[str, Any]
) -> dict[str, AudioSpan]:
    segments = {
        speaker: [AudioSpan.model_validate(span) for span in spans]
        for speaker, spans in metrics["speech_segments"].items()
    }
    offset = 0
    if (recording_start := metrics.get("recording_start")) and (
        relay_start := events[0].data.get("started_at")
    ):
        offset = round(
            (
                datetime.fromisoformat(relay_start) - datetime.fromisoformat(recording_start)
            ).total_seconds()
            * 1000
        )
    return align_turns(turns, segments, offset)


def align_truth(events: list[Event], turns: list[Turn], spans: dict[str, AudioSpan]) -> list[Event]:
    aligned = []
    for event in events:
        if event.type == "truth_change":
            turn = next(
                (
                    t
                    for t in turns
                    if t.speaker == "heckler" and t.start_ms <= event.offset_ms <= t.end_ms
                ),
                None,
            )
            if turn and (span := spans.get(turn.id)):
                event = event.model_copy(
                    update={"offset_ms": span.start_ms, "data": event.data | {"at": span.start_ms}}
                )
        aligned.append(event)
    return aligned


def save_snippets(
    settings: Settings,
    workspace_id: str,
    id: str,
    recording: Recording,
    result: Result,
    timed_turns: set[str] | None = None,
) -> dict[str, dict[str, Any]]:
    cited = {
        citation.turn_id
        for checked in result.claims
        if checked.receipt_valid and checked.outcome is not None
        for citation in ordered_evidence([checked.source, *checked.evidence])
    } | {
        citation.turn_id
        for verdict in result.dimension_verdicts
        for citation in ordered_evidence(verdict.evidence)
    }
    snippets = {}
    for turn in result.transcript:
        if turn.id in cited and (timed_turns is None or turn.id in timed_turns):
            start = max(0, turn.start_ms - SNIPPET_PAD_MS)
            end = min(recording.duration_ms, turn.end_ms + SNIPPET_PAD_MS)
            if end <= start or not turn.start_ms < recording.duration_ms:
                continue
            key = f"snippets/{workspace_id}/{id}/{turn.id}.wav"
            put_audio(settings, key, recording.snippet(start, end))
            snippets[turn.id] = {"key": key, "start_ms": start, "end_ms": end}
    return snippets


def imported_events(call_id: str, turns: list[Turn]) -> tuple[list[Event], dict[int, str]]:
    events = [
        Event(
            seq=0,
            offset_ms=0,
            type="setup",
            data={
                "call_id": call_id,
                "target": "import",
                "persona": "Caller",
                "agent_bug": None,
                "simulated": False,
            },
        ),
        *(
            Event(
                seq=index,
                offset_ms=turn.start_ms,
                type="turn",
                data=turn.model_dump(exclude={"id"}),
            )
            for index, turn in enumerate(turns, 1)
        ),
        Event(
            seq=len(turns) + 1,
            offset_ms=turns[-1].end_ms if turns else 0,
            type="end",
            data={"reason": "goodbye"},
        ),
    ]
    return events, {index: turn.id for index, turn in enumerate(turns, 1)}


async def judge(ctx: dict[str, Any], workspace_id: str, id: str, importing: bool = False) -> None:
    sessions: async_sessionmaker[AsyncSession] = ctx["sessions"]
    redis: ArqRedis = ctx["redis"]
    settings: Settings = ctx["settings"]
    llm: LLMClient = ctx["llm"]
    scripted = isinstance(llm, FakeLLMClient)
    imported_turns: list[Turn] = []
    async with sessions.begin() as session:
        call = await CallRepository(session, workspace_id).get(id, lock=True)
        if call is None and importing and ctx["job_try"] < 6:
            raise Retry(defer=1)
        if call is None or call.status != m.CallStatus.JUDGING:
            return
        imported = call.imported
        scenario = call.scenario_snapshot
        ended_at = call.ended_at
        recording_key = call.recording_key
        timelines = WorkspaceScopedRepository(session, workspace_id, m.Timeline)
        existing = await timelines.page(None, 1, m.Timeline.call_id == id)
        metrics = dict(existing[0].metrics) if existing else {}
        if imported:
            if existing:
                imported_turns = [Turn.model_validate(turn) for turn in existing[0].turns]
            events, turn_ids = imported_events(id, imported_turns)
            scripted = type(llm) is FakeLLMClient
        else:
            events = await consume_events(session, redis, call, settings)
            turn_ids = {
                row.payload["relay_seq"]: f"trn_{row.id.split('_', 1)[1]}"
                for row in await WorkspaceScopedRepository(session, workspace_id, m.CallEvent).list(
                    m.CallEvent.call_id == id, m.CallEvent.type == "turn"
                )
                if "relay_seq" in row.payload
            }
        run = await RunRepository(session, workspace_id).get(call.run_id)
        assert run is not None
        version = await WorkspaceScopedRepository(session, workspace_id, m.AgentVersion).get(
            run.agent_version_id
        )
        assert version is not None
    reason = events[-1].data.get("reason") if events and events[-1].type == "end" else None
    if reason in ("time_limit", "gateway_error"):
        async with sessions.begin() as session:
            call = await CallRepository(session, workspace_id).get(id, lock=True)
            if call is not None:
                await set_status(
                    session,
                    redis,
                    call,
                    m.CallStatus.TIMED_OUT
                    if reason == "time_limit"
                    else m.CallStatus.INTERRUPTED_BY_INFRA,
                    settings=settings,
                )
        return
    connection_check = scenario.get("connection_check")
    expects_recording = (
        settings.telephony_mode == "twilio"
        and scenario.get("channel", "voice") == "voice"
        and not connection_check
        and not imported
    )
    waiting = (
        ended_at is not None
        and (datetime.now(UTC) - ended_at).total_seconds() < settings.recording_wait_seconds
    )
    if expects_recording and not metrics and waiting and ctx["job_try"] < 26:
        ctx["retry_reason"] = "waiting_for_recording"
        raise Retry(defer=5)
    if not connection_check and (not events or events[-1].type != "end") and ctx["job_try"] < 6:
        ctx["retry_reason"] = "missing_end_event"
        raise Retry(defer=1)
    audio_timeline = None
    recording = None
    if imported and recording_key:
        try:
            recording = await asyncio.to_thread(
                lambda: read_wav(
                    get_audio(settings, recording_key),
                    allow_mono=True,
                    input_format=PurePosixPath(recording_key).suffix[1:],
                )
            )
            metrics.update(await asyncio.to_thread(recording_metrics, recording, None))
        except (ValueError, EOFError, wave.Error):
            metrics["evidence_timing_reason"] = "invalid_recording"
        except Exception:
            if ctx["job_try"] < 6:
                raise Retry(defer=2) from None
            metrics["evidence_timing_reason"] = "recording_unavailable"
        metrics["evidence_timing"] = "imported"
    if expects_recording and events and metrics.get("evidence_timing") == "audio" and recording_key:
        relay_turns = transcript_turns(events, turn_ids)
        audio_timeline = recording_alignment(events, relay_turns, metrics) or None
        if audio_timeline:
            try:
                recording = await asyncio.to_thread(
                    lambda: read_wav(get_audio(settings, recording_key))
                )
            except Exception as exc:
                if waiting and ctx["job_try"] < 26:
                    raise Retry(defer=5) from exc
                audio_timeline = None
                metrics["evidence_timing_reason"] = "recording_unavailable"
            else:
                events = align_truth(events, relay_turns, audio_timeline)
        else:
            metrics["evidence_timing_reason"] = "recording_unaligned"
    if expects_recording and audio_timeline is None:
        reason = metrics.get("evidence_timing_reason", "recording_timeout")
        metrics = {"evidence_timing": "relay_events", "evidence_timing_reason": reason}

    result = None
    analysis_error = None
    if not connection_check and events and events[0].type == "setup":
        try:
            with collect_usage() as usage, timing("judge_analysis", call_id=id):
                result = await analyse_events(
                    events,
                    ScriptedJudge("") if scripted else llm,
                    offline=scripted,
                    audio_timeline=audio_timeline,
                    scenario={
                        key: scenario[key]
                        for key in (
                            "title",
                            "goal",
                            "expected_behaviour",
                            "pass_criteria",
                            "fail_conditions",
                            "claims_to_watch_for",
                        )
                        if key in scenario
                    }
                    | {"agent_description": version.description, "agent_prompt": version.prompt},
                    turn_ids=turn_ids,
                    imported=imported,
                )
        except Exception as exc:
            log.exception("judge_analysis_failed")
            if ctx["job_try"] < 6 or (expects_recording and waiting and ctx["job_try"] < 29):
                raise Retry(defer=min(5, ctx["job_try"])) from exc
            analysis_error = JobError.from_exception(exc, "Call analysis could not finish.").message
        finally:
            if imported and result is not None and not (usage.input_tokens or usage.output_tokens):
                estimated = result.estimated_usage["smart"]
                usage = TokenUsage(estimated.input_tokens, estimated.output_tokens)
            if usage.input_tokens or usage.output_tokens:
                async with sessions.begin() as session:
                    call = await CallRepository(session, workspace_id).get(id, lock=True)
                    if call is not None:
                        await record_costs(session, call, settings, smart_attempt=usage)
    async with sessions.begin() as session:
        call = await CallRepository(session, workspace_id).get(id, lock=True)
        if call is None or call.status != m.CallStatus.JUDGING:
            return
        run = await RunRepository(session, workspace_id).get(call.run_id)
        assert run is not None
        if connection_check:
            await set_status(session, redis, call, m.CallStatus.DONE, settings=settings)
            return
        snippets: dict[str, dict[str, Any]] = {}
        if recording is not None:
            if imported and call.ended_at is not None:
                call.started_at = call.ended_at - timedelta(milliseconds=recording.duration_ms)
            if result is not None:
                try:
                    snippets = await asyncio.to_thread(
                        save_snippets,
                        settings,
                        workspace_id,
                        id,
                        recording,
                        result,
                        set(scenario.get("timed_turns", [])) if imported else None,
                    )
                except Exception as exc:
                    if ctx["job_try"] < 6 or (waiting and ctx["job_try"] < 29):
                        raise Retry(defer=2) from exc
                    metrics["evidence_timing_reason"] = "snippet_storage_failed"
        claims = WorkspaceScopedRepository(session, workspace_id, m.Claim)
        findings = WorkspaceScopedRepository(session, workspace_id, m.Finding)
        outcome = m.VerdictOutcome.INCONCLUSIVE
        explanation = analysis_error or "Complete, aligned evidence was unavailable."
        citations: list[Citation] = []
        contradicted: dict[str, tuple[m.Claim, m.Finding]] = {}
        turns = imported_turns
        changes = []
        if result is not None:
            turns = result.transcript
            lags = result.relay_latency_ms["agent"] if not imported else []
            for event in result.truth_ledger:
                if event.type == "truth_change":
                    turn = next(
                        (
                            t
                            for t in turns
                            if t.start_ms <= event.offset_ms <= t.end_ms and t.speaker == "heckler"
                        ),
                        None,
                    )
                    if turn is not None:
                        changes.append(
                            {
                                "turn_id": turn.id,
                                "field": event.data["field"],
                                "before": event.data["from"],
                                "after": event.data["to"],
                                "offset_ms": event.offset_ms,
                            }
                        )
            metrics = {
                "summary": result.summary,
                "latency_p50_ms": round(median(lags)) if lags else None,
                "longest_silence_ms": max(lags, default=None),
                "overlap_count": 0,
                "interrupt_attempts": result.interrupt_attempts,
                "evidence_timing": result.evidence_timing,
            } | metrics
            outcome = result.verdict
            if result.inconclusive_reason:
                explanation = result.inconclusive_reason
            for checked in result.claims:
                if not checked.receipt_valid or checked.outcome is None:
                    continue
                evidence = [checked.source, *checked.evidence]
                row = await claims.add(
                    call_id=id,
                    turn_id=checked.source.turn_id,
                    text=checked.source.quote,
                    summary=checked.statement,
                    type=checked.category or "action_or_fact",
                    outcome=checked.outcome,
                    reasoning=checked.reasoning,
                    receipt=receipt(evidence, snippets),
                )
                if checked.outcome == m.ClaimOutcome.CONTRADICTED:
                    finding = await findings.add(
                        call_id=id,
                        claim_id=row.id,
                        category=checked.category or "false_confirmation",
                        severity=m.Severity.HIGH,
                        likely_cause=checked.reasoning,
                        dimensions=["claim_truth"],
                    )
                    contradicted[checked.id] = (row, finding)
                    if outcome == m.VerdictOutcome.FAIL:
                        citations.extend(evidence)
                        explanation = checked.reasoning
                if outcome == m.VerdictOutcome.PASS:
                    citations.extend(evidence)
                    explanation = (
                        "The agent read back details consistent with the caller's request."
                    )
        if metrics or turns:
            timelines = WorkspaceScopedRepository(session, workspace_id, m.Timeline)
            existing = await timelines.page(None, 1, m.Timeline.call_id == id)
            timeline = (
                existing[0]
                if existing
                else await timelines.add(call_id=id, turns=[], truth_ledger=[], metrics={})
            )
            timeline.turns = [turn.model_dump(mode="json") for turn in turns]
            timeline.truth_ledger = changes
            timeline.metrics = metrics
        verdicts = WorkspaceScopedRepository(session, workspace_id, m.Verdict)
        model = "fake" if scripted else settings.llm_smart_model
        for dimension in result.dimension_verdicts if result is not None else ():
            failed = dimension.outcome == m.VerdictOutcome.FAIL
            severity = m.Severity(scenario.get("severity", m.Severity.MEDIUM)) if failed else None
            verdict_row = await verdicts.add(
                call_id=id,
                dimension=dimension.dimension,
                outcome=dimension.outcome,
                explanation=dimension.explanation,
                severity=severity,
                confidence=dimension.confidence,
                validated=bool(dimension.evidence),
                receipt=receipt(dimension.evidence, snippets),
                judge_version=run.judge_version,
                judge_model=model,
            )
            if failed and severity is not None:
                cited_quotes = {cite.turn_id: cite.quote for cite in dimension.evidence}
                related = [
                    finding
                    for key, (claim, finding) in contradicted.items()
                    if (quote := cited_quotes.get(claim.turn_id))
                    and (
                        (
                            key in dimension.claim_ids
                            and (quote in claim.text or claim.text in quote)
                        )
                        or (not dimension.claim_ids and claim.text in quote)
                    )
                ]
                for finding in related:
                    finding.dimensions = [*finding.dimensions, dimension.dimension]
                    if list(m.Severity).index(severity) < list(m.Severity).index(finding.severity):
                        finding.severity = severity
                        finding.verdict_id = verdict_row.id
                        finding.likely_cause = dimension.explanation
                if related:
                    continue
                await findings.add(
                    call_id=id,
                    verdict_id=verdict_row.id,
                    category=dimension.dimension,
                    severity=severity,
                    likely_cause=dimension.explanation,
                    dimensions=[dimension.dimension],
                )
        await verdicts.add(
            call_id=id,
            dimension="claim_truth",
            outcome=outcome,
            explanation=explanation,
            severity=m.Severity.HIGH if outcome == m.VerdictOutcome.FAIL else None,
            confidence=None,
            receipt=receipt(citations, snippets),
            validated=bool(citations),
            judge_version=run.judge_version,
            judge_model=model,
        )
        view = await call_view(session, call)
        for verification in await WorkspaceScopedRepository(
            session, workspace_id, m.Verification
        ).list(m.Verification.after_call_id == id):
            if view.verdict == m.VerdictOutcome.PASS:
                verification.outcome = m.VerificationResult.FIX_VERIFIED
            elif view.verdict == m.VerdictOutcome.FAIL:
                locked = await WorkspaceScopedRepository(session, workspace_id, m.LockedTest).get(
                    verification.locked_test_id
                )
                assert locked is not None
                source = await findings.get(locked.source_finding_id)
                assert source is not None
                matching = any(
                    finding.category == source.category or source.category in finding.dimensions
                    for finding in await findings.list(m.Finding.call_id == id)
                )
                verification.outcome = (
                    m.VerificationResult.STILL_FAILING
                    if matching
                    else m.VerificationResult.NEW_FAILURE
                )
        await set_status(
            session,
            redis,
            call,
            m.CallStatus.DONE,
            s.CallVerdictEvent(
                call_id=id,
                verdict=view.verdict or m.VerdictOutcome.INCONCLUSIVE,
                claim_counts=view.claim_counts,
            ),
            settings=settings,
        )
    await redis.delete(f"{settings.redis_key_prefix}call:{id}")
