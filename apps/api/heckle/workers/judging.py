"""Validate persisted call evidence and append its analysis."""

from statistics import median
from typing import Any

import structlog
from arq import Retry
from arq.connections import ArqRedis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from heckle.api import schemas as s
from heckle.api.call_data import call_view
from heckle.core.config import Settings
from heckle.core.ids import new_id
from heckle.core.logging import timing
from heckle.domain import models as m
from heckle.domain.repo import CallRepository, RunRepository, WorkspaceScopedRepository
from heckle.judge.analysis import Citation, analyse_events, ordered_evidence
from heckle.llm import FakeLLMClient, LLMClient
from heckle.llm.usage import collect_usage
from heckle.tools.relay_simulator import ScriptedJudge
from heckle.workers.costs import record_costs
from heckle.workers.orchestrator import consume_events
from heckle.workers.status import set_status

log = structlog.get_logger(__name__)


def receipt(citations: list[Citation]) -> dict[str, Any]:
    return (
        {
            "evidence": [
                {"turn_id": c.turn_id, "quote": c.quote, "offset_ms": c.at_ms}
                for c in ordered_evidence(citations)
            ]
        }
        if citations
        else {}
    )


async def judge(ctx: dict[str, Any], workspace_id: str, id: str) -> None:
    sessions: async_sessionmaker[AsyncSession] = ctx["sessions"]
    redis: ArqRedis = ctx["redis"]
    settings: Settings = ctx["settings"]
    llm: LLMClient = ctx["llm"]
    scripted = isinstance(llm, FakeLLMClient)
    async with sessions.begin() as session:
        call = await CallRepository(session, workspace_id).get(id, lock=True)
        if call is None or call.status != m.CallStatus.JUDGING:
            return
        events = await consume_events(session, redis, call, settings)
        scenario = call.scenario_snapshot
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
    if not connection_check and (not events or events[-1].type != "end") and ctx["job_try"] < 6:
        ctx["retry_reason"] = "missing_end_event"
        raise Retry(defer=1)
    result = None
    if not connection_check and events and events[0].type == "setup":
        try:
            with collect_usage() as usage, timing("judge_analysis", call_id=id):
                result = await analyse_events(
                    events,
                    ScriptedJudge("") if scripted else llm,
                    offline=scripted,
                    audio_timeline=None
                    if (
                        events[0].data["simulated"]
                        or scenario.get("heckler", {}).get("category") == "security"
                    )
                    else {},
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
                    turn_ids={event.seq: new_id("trn") for event in events if event.type == "turn"},
                )
        except Exception as exc:
            log.warning("judge_analysis_failed", error_type=type(exc).__name__)
            if ctx["job_try"] < 6:
                raise Retry(defer=ctx["job_try"]) from exc
        finally:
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
        claims = WorkspaceScopedRepository(session, workspace_id, m.Claim)
        findings = WorkspaceScopedRepository(session, workspace_id, m.Finding)
        outcome = m.VerdictOutcome.INCONCLUSIVE
        explanation = "Complete, aligned evidence was unavailable."
        citations: list[Citation] = []
        contradicted: dict[str, tuple[m.Claim, m.Finding]] = {}
        if result is not None:
            turns = result.transcript
            lags = result.relay_latency_ms["agent"]
            changes = []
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
            await WorkspaceScopedRepository(session, workspace_id, m.Timeline).add(
                call_id=id,
                turns=[turn.model_dump(mode="json") for turn in turns],
                truth_ledger=changes,
                metrics={
                    "summary": result.summary,
                    "latency_p50_ms": round(median(lags)) if lags else None,
                    "longest_silence_ms": max(lags, default=None),
                    "overlap_count": 0,
                    "interrupt_attempts": result.interrupt_attempts,
                    "evidence_timing": result.evidence_timing,
                },
            )
            outcome = result.verdict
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
                    receipt=receipt(evidence),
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
                receipt=receipt(dimension.evidence),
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
            receipt=receipt(citations),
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
