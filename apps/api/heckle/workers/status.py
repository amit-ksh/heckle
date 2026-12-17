"""Persist call transitions and publish ordered run updates."""

from datetime import UTC, datetime
from decimal import Decimal

from arq.connections import ArqRedis
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from heckle.api import schemas as s
from heckle.api.call_data import CONNECTION_FAILURES, call_views
from heckle.core.config import Settings
from heckle.domain import models as m
from heckle.domain.ci import check_result, receipt_headline, run_url
from heckle.domain.repo import CallRepository, RunRepository, WorkspaceScopedRepository
from heckle.workers.alerts import matching_channels, notify_low_credits, queue_delivery
from heckle.workers.costs import record_costs
from heckle.workers.queue import QUEUE, enqueue

ACTIVE = {m.CallStatus.QUEUED, m.CallStatus.DIALING, m.CallStatus.IN_CALL}
TERMINAL = CONNECTION_FAILURES | {m.CallStatus.DONE}
PROVIDER_STATUSES = {
    "queued": m.CallStatus.QUEUED,
    "initiated": m.CallStatus.DIALING,
    "ringing": m.CallStatus.DIALING,
    "in-progress": m.CallStatus.IN_CALL,
    "completed": m.CallStatus.JUDGING,
    "no-answer": m.CallStatus.NO_ANSWER,
    "busy": m.CallStatus.COULDNT_CONNECT,
    "failed": m.CallStatus.COULDNT_CONNECT,
    "canceled": m.CallStatus.CANCELLED,
    "timed_out": m.CallStatus.TIMED_OUT,
    "interrupted_by_infra": m.CallStatus.INTERRUPTED_BY_INFRA,
}


def run_channel(workspace_id: str, run_id: str, prefix: str = "") -> str:
    return f"{prefix}heckle:run:{workspace_id}:{run_id}"


async def publish(
    redis: ArqRedis, workspace_id: str, run_id: str, events: list[s.RunEvent], *, prefix: str = ""
) -> None:
    channel = run_channel(workspace_id, run_id, prefix)
    async with redis.pipeline() as pipe:
        for event in events:
            pipe.xadd(channel, {"event": event.model_dump_json()}, maxlen=256)
        pipe.expire(channel, 86_400)
        pipe.publish(channel, "updated")
        await pipe.execute()


async def set_status(
    session: AsyncSession,
    redis: ArqRedis,
    call: m.Call,
    status: m.CallStatus,
    verdict: s.CallVerdictEvent | None = None,
    *,
    settings: Settings,
    queue: str = QUEUE,
) -> None:
    answered = status in (m.CallStatus.IN_CALL, m.CallStatus.JUDGING)
    if status == m.CallStatus.JUDGING and call.scenario_snapshot.get("connection_check"):
        status = m.CallStatus.DONE
    if call.status == status or call.status in TERMINAL:
        return
    if (
        status == m.CallStatus.QUEUED
        or (status == m.CallStatus.DIALING and call.status != m.CallStatus.QUEUED)
        or (
            call.status == m.CallStatus.JUDGING
            and status
            not in (
                m.CallStatus.DONE,
                m.CallStatus.CANCELLED,
                m.CallStatus.TIMED_OUT,
                m.CallStatus.INTERRUPTED_BY_INFRA,
                m.CallStatus.VOICEMAIL,
            )
        )
    ):
        return
    run = await RunRepository(session, call.workspace_id).get(call.run_id, lock=True)
    assert run is not None
    call.status = status
    if answered and call.started_at is None:
        call.started_at = datetime.now(UTC)
    if status == m.CallStatus.JUDGING or status in TERMINAL:
        call.ended_at = call.ended_at or datetime.now(UTC)
    if status in CONNECTION_FAILURES and status != m.CallStatus.CANCELLED:
        await session.execute(
            update(m.Verification)
            .where(
                m.Verification.workspace_id == call.workspace_id,
                m.Verification.after_call_id == call.id,
            )
            .values(outcome=m.VerificationResult.CONNECTION_FAILED)
        )
    await session.flush()
    calls = await CallRepository(session, call.workspace_id).list(m.Call.run_id == call.run_id)
    completed = sum(row.status in TERMINAL for row in calls)
    events: list[s.RunEvent] = [s.CallStatusEvent(call_id=call.id, status=status)]
    if verdict is not None:
        events.append(verdict)
    events.append(
        s.RunProgressEvent(run_id=run.id, completed_calls=completed, total_calls=len(calls))
    )
    if run.status != "cancelled":
        if completed == len(calls):
            run.status = "done"
            events.append(s.RunDoneEvent(run_id=run.id, status="done"))
        else:
            run.status = "running"
    if status == m.CallStatus.JUDGING:
        await enqueue(redis, "judge", call.workspace_id, call.id, queue=queue)
    await publish(redis, call.workspace_id, run.id, events, prefix=settings.redis_key_prefix)
    if run.status == "done" or (verdict and verdict.verdict == m.VerdictOutcome.FAIL):
        await notify_call_alerts(session, redis, settings, run, calls, call, verdict)


async def notify_call_alerts(
    session: AsyncSession,
    redis: ArqRedis,
    settings: Settings,
    run: m.Run,
    calls: list[m.Call],
    call: m.Call,
    verdict: s.CallVerdictEvent | None,
) -> None:
    workspace_id = run.workspace_id
    run_channels = []
    ci_channels = []
    if run.status == "done":
        run_channels = await matching_channels(session, settings, workspace_id, "run.failed")
        ci_channels = await matching_channels(session, settings, workspace_id, "ci_check.failed")
    regressions = []
    if verdict and verdict.verdict == m.VerdictOutcome.FAIL:
        regressions = await matching_channels(
            session, settings, workspace_id, "locked_test.regressed"
        )
    if not (run_channels or ci_channels or regressions):
        return

    views = await call_views(
        session, workspace_id, calls if run_channels or ci_channels else [call]
    )
    failures = {
        view.id: receipt_headline(view) for view in views if view.verdict == m.VerdictOutcome.FAIL
    }
    if not failures:
        return
    version = await WorkspaceScopedRepository(session, workspace_id, m.AgentVersion).get(
        run.agent_version_id
    )
    assert version is not None
    agent = await WorkspaceScopedRepository(session, workspace_id, m.Agent).get(version.agent_id)
    assert agent is not None
    payload = {
        "agent": agent.name,
        "agent_id": agent.id,
        "run_id": run.id,
        "details_url": run_url(settings, run.id),
    }
    for channel in run_channels:
        await queue_delivery(
            session,
            redis,
            settings,
            channel,
            "run.failed",
            run.id,
            {
                **payload,
                "title": "Heckle run failed",
                "receipt_headline": next(iter(failures.values())),
            },
        )
    if regressions and call.id in failures:
        replays = await WorkspaceScopedRepository(session, workspace_id, m.Verification).list(
            m.Verification.after_call_id == call.id,
        )
        for replay in replays:
            for channel in regressions:
                await queue_delivery(
                    session,
                    redis,
                    settings,
                    channel,
                    "locked_test.regressed",
                    replay.id,
                    {
                        **payload,
                        "title": "Locked test regressed",
                        "locked_test_id": replay.locked_test_id,
                        "receipt_headline": failures[call.id],
                    },
                )
    if ci_channels:
        checks = await WorkspaceScopedRepository(session, workspace_id, m.CiCheck).page(
            None,
            1,
            m.CiCheck.run_id == run.id,
        )
        if checks:
            status, results, _ = check_result(run, calls, views)
            if status == "failed":
                headline = next(r.receipt_headline for r in results if r.status == "regressed")
                for channel in ci_channels:
                    await queue_delivery(
                        session,
                        redis,
                        settings,
                        channel,
                        "ci_check.failed",
                        checks[0].id,
                        {
                            **payload,
                            "title": "Heckle CI check failed",
                            "ci_check_id": checks[0].id,
                            "receipt_headline": headline,
                        },
                    )


async def append_callback(
    session: AsyncSession,
    call: m.Call,
    event_type: str,
    payload: dict[str, str],
    *,
    recording_sid: str | None = None,
) -> bool:
    if call.purged_at is not None:
        return False
    events = WorkspaceScopedRepository(session, call.workspace_id, m.CallEvent)
    filters = [m.CallEvent.call_id == call.id, m.CallEvent.type == event_type]
    if recording_sid is not None:
        filters.append(m.CallEvent.payload["recording_sid"].as_string() == recording_sid)
    duplicate = await events.page(None, 1, *filters)
    if duplicate:
        return False
    seq = await session.scalar(
        select(func.coalesce(func.max(m.CallEvent.seq), 0)).where(
            m.CallEvent.workspace_id == call.workspace_id,
            m.CallEvent.call_id == call.id,
        )
    )
    await events.add(
        call_id=call.id,
        seq=(seq or 0) + 1,
        type=event_type,
        offset_ms=0,
        payload=payload,
    )
    return True


async def record_provider_status(
    session: AsyncSession,
    redis: ArqRedis,
    call: m.Call,
    status: str,
    *,
    queue: str,
    settings: Settings,
    duration_seconds: int | None = None,
    voicemail: bool = False,
) -> None:
    if await append_callback(
        session,
        call,
        f"twilio.status.{status}",
        {"call_status": status},
    ):
        if duration_seconds is not None:
            call.provider_duration_seconds = duration_seconds
        await set_status(
            session,
            redis,
            call,
            m.CallStatus.VOICEMAIL if voicemail else PROVIDER_STATUSES[status],
            queue=queue,
            settings=settings,
        )
        if (
            settings.telephony_mode == "twilio"
            and call.scenario_snapshot.get("channel", "voice") == "voice"
            and call.ended_at is not None
        ):
            await meter_telephony(session, redis, call, settings)


async def meter_telephony(
    session: AsyncSession, redis: ArqRedis, call: m.Call, settings: Settings
) -> None:
    seconds = call.provider_duration_seconds
    if seconds is None:
        seconds = call.recording_duration_seconds
    if seconds is not None:
        await record_costs(session, call, settings, twilio_seconds=Decimal(seconds))
        if seconds and call.status != m.CallStatus.VOICEMAIL:
            await notify_low_credits(session, redis, settings, call.workspace_id)
