"""Dial queued calls, enforce capacity and hand completed calls to judging."""

import asyncio
from time import monotonic
from typing import Any

import structlog
from arq import Retry
from arq.connections import ArqRedis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from heckle.core.config import Settings
from heckle.domain import models as m
from heckle.domain.repo import (
    AgentRepository,
    CallRepository,
    RunRepository,
    WorkspaceScopedRepository,
)
from heckle.gateway.events import Event
from heckle.gateway.heckler import PersonaId
from heckle.gateway.relay import MAX_CALL_SECONDS
from heckle.gateway.streams import stream_sink
from heckle.llm import LLMClient
from heckle.telephony.numbers import NumberError, normalise_number
from heckle.telephony.provider import DialCall, create_provider
from heckle.workers.limits import release, reserve
from heckle.workers.queue import enqueue
from heckle.workers.status import ACTIVE, record_provider_status, set_status

log = structlog.get_logger(__name__)


async def consume_events(session: AsyncSession, redis: ArqRedis, call: m.Call) -> list[Event]:
    """Copy the relay stream under the call lock so a retry cannot append twice."""
    repo = WorkspaceScopedRepository(session, call.workspace_id, m.CallEvent)
    rows = await repo.list(m.CallEvent.call_id == call.id)
    sequence = max((row.seq for row in rows), default=0)
    events = {
        row.payload["relay_seq"]: Event(
            seq=row.payload["relay_seq"],
            type=row.type,
            offset_ms=row.offset_ms,
            data=row.payload["data"],
        )
        for row in rows
        if "relay_seq" in row.payload
    }
    for _, fields in await redis.xrange(f"call:{call.id}"):
        event = Event.model_validate_json(fields[b"event"])
        if event.seq in events:
            continue
        events[event.seq] = event
        sequence += 1
        await repo.add(
            call_id=call.id,
            seq=sequence,
            type=event.type,
            offset_ms=event.offset_ms,
            payload={"relay_seq": event.seq, "data": event.data},
        )
    return [events[key] for key in sorted(events)]


async def dial(ctx: dict[str, Any], workspace_id: str, id: str) -> None:
    settings: Settings = ctx["settings"]
    sessions: async_sessionmaker[AsyncSession] = ctx["sessions"]
    redis: ArqRedis = ctx["redis"]
    llm: LLMClient = ctx["llm"]
    leased_phone: str | None = None
    sid: str | None = None
    request: DialCall | None = None

    async def callback(dial_call: DialCall, provider_id: str, status: str) -> None:
        async with sessions.begin() as session:
            row = await CallRepository(session, workspace_id).get(dial_call.id, lock=True)
            if row is not None:
                if row.twilio_call_sid not in (None, provider_id):
                    return
                row.twilio_call_sid = provider_id
                await record_provider_status(
                    session,
                    redis,
                    row,
                    status,
                    queue=ctx["queue_name"],
                )

    provider = create_provider(settings, callback, stream_sink(redis), llm)
    try:
        async with sessions.begin() as session:
            workspace = await session.scalar(
                select(m.Workspace).where(m.Workspace.id == workspace_id).with_for_update()
            )
            call = await CallRepository(session, workspace_id).get(id, lock=True)
            if workspace is None or call is None:
                return
            if call.status == m.CallStatus.QUEUED:
                run = await RunRepository(session, workspace_id).get(call.run_id)
                assert run is not None
                version = await WorkspaceScopedRepository(
                    session, workspace_id, m.AgentVersion
                ).get(run.agent_version_id)
                assert version is not None
                agent = await AgentRepository(session, workspace_id).get(version.agent_id)
                assert agent is not None
                try:
                    phone = normalise_number(agent.phone_number)
                except NumberError:
                    phone = ""
                authorised = agent.authorisation_attested_by and agent.authorisation_kind in (
                    m.AuthorisationKind.OWNED,
                    m.AuthorisationKind.PERMISSION,
                )
                public_simulation = (
                    workspace_id == m.PUBLIC_WORKSPACE_ID and settings.telephony_mode == "simulated"
                )
                if (
                    not phone
                    or not (authorised or public_simulation)
                    or call.scenario_snapshot.get("target_number", phone) != phone
                ):
                    await set_status(session, redis, call, m.CallStatus.COULDNT_CONNECT)
                    return
                seconds = max(
                    1,
                    min(
                        int(
                            call.scenario_snapshot.get(
                                "max_call_duration_ms", run.max_call_seconds * 1000
                            )
                        )
                        // 1000,
                        MAX_CALL_SECONDS,
                    ),
                )
                if not await reserve(
                    redis,
                    workspace_id,
                    phone,
                    id,
                    cps=settings.global_calls_per_second,
                    workspace_limit=int(
                        workspace.limits.get("concurrent_calls", settings.free_concurrent_calls)
                    ),
                    target_limit=settings.target_concurrent_calls,
                    lease_seconds=seconds + 45,
                ):
                    raise Retry(defer=0.25)
                leased_phone = phone
                traits = call.scenario_snapshot.get("heckler", {}).get("traits", {})
                persona: PersonaId = (
                    "interrupter" if traits.get("interruptions") else "mind_changer"
                )
                request = DialCall(
                    id=id,
                    workspace_id=workspace_id,
                    phone=phone,
                    persona=persona,
                    max_seconds=seconds,
                    simulated_agent_bug=call.scenario_snapshot.get(
                        "simulated_agent_bug",
                        agent.simulated_agent_bug,
                    ),
                    identity_name=call.scenario_snapshot.get("identity", {}).get("name"),
                    connection_check=bool(call.scenario_snapshot.get("connection_check")),
                )
                await set_status(session, redis, call, m.CallStatus.DIALING)
            elif call.status in ACTIVE:
                # Never place a second call after an ambiguous provider delivery.
                sid = call.twilio_call_sid
                await set_status(session, redis, call, m.CallStatus.INTERRUPTED_BY_INFRA)

        if request:
            try:
                timeout = request.max_seconds + 5 if settings.telephony_mode == "simulated" else 15
                async with asyncio.timeout(timeout):
                    sid = await provider.place_call(request)
            except Exception:
                log.warning("call_placement_failed", call_id=id)
                async with sessions.begin() as session:
                    call = await CallRepository(session, workspace_id).get(id, lock=True)
                    assert call is not None
                    await set_status(session, redis, call, m.CallStatus.COULDNT_CONNECT)
            if sid:
                async with sessions.begin() as session:
                    call = await CallRepository(session, workspace_id).get(id, lock=True)
                    assert call is not None
                    call.twilio_call_sid = sid
                deadline = monotonic() + request.max_seconds + 5
                while True:
                    async with sessions.begin() as session:
                        call = await CallRepository(session, workspace_id).get(id, lock=True)
                        assert call is not None
                        if call.status not in ACTIVE:
                            break
                        if monotonic() >= deadline:
                            await set_status(session, redis, call, m.CallStatus.TIMED_OUT)
                            break
                    await asyncio.sleep(0.05 if settings.telephony_mode == "simulated" else 0.5)
        if sid and call.status in {
            m.CallStatus.CANCELLED,
            m.CallStatus.TIMED_OUT,
            m.CallStatus.INTERRUPTED_BY_INFRA,
        }:
            try:
                await provider.hang_up(sid)
            except Exception:
                log.warning("provider_hangup_failed", call_id=id)
    finally:
        if leased_phone is not None:
            await release(redis, workspace_id, leased_phone, id)

    async with sessions.begin() as session:
        call = await CallRepository(session, workspace_id).get(id, lock=True)
        assert call is not None
        await consume_events(session, redis, call)
        if call.status == m.CallStatus.JUDGING:
            await enqueue(redis, "judge", workspace_id, id, queue=ctx["queue_name"])
