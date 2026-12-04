"""Persist call transitions and publish ordered run updates."""

from datetime import UTC, datetime
from decimal import Decimal

from arq.connections import ArqRedis
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from heckle.api import schemas as s
from heckle.api.call_data import CONNECTION_FAILURES
from heckle.core.config import Settings
from heckle.domain import models as m
from heckle.domain.repo import CallRepository, RunRepository, WorkspaceScopedRepository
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
    duration_seconds: int | None = None,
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
            )
        )
    ):
        return
    run = await RunRepository(session, call.workspace_id).get(call.run_id, lock=True)
    assert run is not None
    was_ended = call.ended_at is not None
    call.status = status
    if answered and call.started_at is None:
        call.started_at = datetime.now(UTC)
    if status == m.CallStatus.JUDGING or status in TERMINAL:
        call.ended_at = call.ended_at or datetime.now(UTC)
        if duration_seconds is not None or not was_ended:
            seconds = Decimal(0)
            if settings.telephony_mode == "twilio":
                if duration_seconds is not None:
                    seconds = Decimal(duration_seconds)
                elif call.started_at:
                    seconds = Decimal(str((call.ended_at - call.started_at).total_seconds()))
            await record_costs(session, call, settings, twilio_seconds=max(Decimal(0), seconds))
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


async def append_callback(
    session: AsyncSession,
    call: m.Call,
    event_type: str,
    payload: dict[str, str],
) -> bool:
    events = WorkspaceScopedRepository(session, call.workspace_id, m.CallEvent)
    duplicate = await events.page(
        None, 1, m.CallEvent.call_id == call.id, m.CallEvent.type == event_type
    )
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
) -> None:
    if await append_callback(
        session,
        call,
        f"twilio.status.{status}",
        {"call_status": status},
    ):
        if call.status in TERMINAL and duration_seconds is not None:
            await record_costs(session, call, settings, twilio_seconds=Decimal(duration_seconds))
        await set_status(
            session,
            redis,
            call,
            PROVIDER_STATUSES[status],
            queue=queue,
            settings=settings,
            duration_seconds=duration_seconds,
        )
