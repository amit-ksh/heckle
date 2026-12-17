"""Run estimates, admission, persistence, and the v0 event stream."""

from collections import Counter, defaultdict
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from decimal import Decimal
from statistics import median
from typing import cast

from arq.connections import ArqRedis
from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from pydantic import TypeAdapter
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from heckle.api import schemas as s
from heckle.api.auth import Context, RequestContext, permit
from heckle.api.call_data import call_views
from heckle.api.common import (
    Cursor,
    Limit,
    lock_workspace,
    paginate,
    require,
    require_free_agent_slot,
)
from heckle.api.dependencies import Session
from heckle.api.errors import ApiError, errors, missing
from heckle.api.gauntlets import get_heckler, require_heckler_features, save_scenario, scenario_view
from heckle.api.permissions import UPGRADE_URL
from heckle.core.config import Settings
from heckle.domain import models as m
from heckle.domain.admission import AdmissionContext, DialPlan, Refusal, check_can_dial
from heckle.domain.credits import Plan, current_grant, usage
from heckle.domain.repo import (
    AgentRepository,
    CallRepository,
    RunRepository,
    WorkspaceScopedRepository,
)
from heckle.gateway.relay import MAX_CALL_SECONDS
from heckle.judge.analysis import response_latencies
from heckle.judge.metrics import percentile
from heckle.workers.queue import enqueue
from heckle.workers.status import ACTIVE, TERMINAL, publish, run_channel

router = APIRouter(tags=["runs"], responses=errors(401, 403, 404, 409, 422, 429, 503))
test_calls = APIRouter(tags=["agents"], responses=errors(401, 403, 404, 422, 429, 503))

EVENT_SCHEMA = TypeAdapter[s.RunEvent](s.RunEvent).json_schema(
    mode="serialization",
    ref_template="#/components/schemas/{model}",
)


async def run_target(
    session: AsyncSession,
    ctx: RequestContext,
    body: s.RunCreate,
) -> tuple[m.Agent, m.AgentVersion, list[m.Scenario]]:
    if bool(body.gauntlet_id) == bool(body.scenario_id) or (
        body.scenario_ids and not body.gauntlet_id
    ):
        raise ApiError(422, "validation_error", "Select a gauntlet or a single scenario")
    version = await require(
        WorkspaceScopedRepository(session, ctx.workspace_id, m.AgentVersion),
        body.agent_version_id,
    )
    agent = await require(AgentRepository(session, ctx.workspace_id), version.agent_id)
    scenarios = WorkspaceScopedRepository(session, ctx.workspace_id, m.Scenario)
    gauntlets = WorkspaceScopedRepository(session, ctx.workspace_id, m.Gauntlet)
    if body.scenario_id:
        selected = [await require(scenarios, body.scenario_id)]
        gauntlet_id = selected[0].gauntlet_id
    else:
        assert body.gauntlet_id is not None
        gauntlet_id = body.gauntlet_id
        selected = await scenarios.list(m.Scenario.gauntlet_id == gauntlet_id)
        if body.scenario_ids:
            by_id = {scenario.id: scenario for scenario in selected}
            if set(body.scenario_ids) - by_id.keys():
                raise missing("Scenario")
            selected = [by_id[id] for id in dict.fromkeys(body.scenario_ids)]
    if gauntlet_id is not None:
        gauntlet = await require(gauntlets, gauntlet_id)
        if gauntlet.agent_id != agent.id:
            raise ApiError(422, "validation_error", "The run target belongs to a different agent")
        if gauntlet.generation_status == "queued":
            raise ApiError(409, "conflict", "Gauntlet generation is still queued")
    if not selected:
        raise ApiError(422, "validation_error", "The run target has no scenarios")
    if any(scenario.details.get("import_source") for scenario in selected):
        raise ApiError(422, "validation_error", "Draft a runnable scenario from the import first")
    return agent, version, selected


def estimate_run(
    settings: Settings,
    durations_ms: list[int],
    budget_cents: int,
    channel: str = "voice",
) -> s.RunEstimate:
    duration = sum(durations_ms)
    cents = (duration * settings.estimated_cents_per_minute + 59_999) // 60_000
    if settings.telephony_mode == "twilio" and channel == "voice":
        minutes = sum((ms + 59_999) // 60_000 for ms in durations_ms)
        cents = max(cents, minutes * settings.telephony_price_per_minute_cents)
    return s.RunEstimate(
        call_count=len(durations_ms),
        estimated_duration_ms=duration,
        estimated_cost_cents=cents,
        budget_cents=budget_cents,
    )


async def admit(
    session: AsyncSession,
    workspace: m.Workspace,
    agent: m.Agent,
    estimate: s.RunEstimate,
    settings: Settings,
    plan: Plan,
    durations_ms: list[int],
) -> None:
    call_cap_ms = func.coalesce(
        m.Call.scenario_snapshot["max_call_duration_ms"].as_integer(),
        m.Run.max_call_seconds * 1000,
    )
    active_calls, reserved = (
        await session.execute(
            select(
                func.count(m.Call.id),
                func.coalesce(
                    func.sum(func.ceil(call_cap_ms / 60_000)).filter(
                        m.Call.scenario_snapshot["credit_billable"].as_boolean().is_not(False)
                    ),
                    0,
                ),
            )
            .join(m.Run, (m.Run.id == m.Call.run_id) & (m.Run.workspace_id == m.Call.workspace_id))
            .where(m.Call.workspace_id == workspace.id, m.Call.status.in_(ACTIVE)),
        )
    ).one()
    needed = remaining = 0
    if settings.telephony_mode == "twilio" and agent.channel == "voice":
        grant = await current_grant(session, workspace.id, plan)
        used, _ = await usage(session, grant)
        needed = sum((duration + 59_999) // 60_000 for duration in durations_ms)
        remaining = max(0, grant.amount - used - int(reserved))
    ctx = AdmissionContext(
        workspace_id=workspace.id,
        concurrent_calls=int(
            workspace.limits.get("concurrent_calls", settings.free_concurrent_calls)
        ),
        active_calls=active_calls,
        credits_remaining=remaining,
    )
    dial = DialPlan(
        calls=estimate.call_count,
        credits_needed=needed,
        budget_cents=estimate.budget_cents,
        estimated_cost_cents=estimate.estimated_cost_cents,
    )
    refusal = check_can_dial(ctx, agent, dial)
    if refusal == Refusal.NOT_AUTHORISED_NUMBER:
        raise ApiError(403, refusal, "Attest ownership or permission before testing the number")
    if refusal == Refusal.BLOCKED_NUMBER:
        raise ApiError(422, refusal, "This destination is blocked")
    if refusal == Refusal.BUDGET_EXCEEDED:
        raise ApiError(
            422,
            refusal,
            "The estimate exceeds the run budget",
            estimated_cost_cents=estimate.estimated_cost_cents,
        )
    if refusal == Refusal.INSUFFICIENT_CREDITS:
        raise ApiError(
            429,
            refusal,
            "The run needs more call credits than are available",
            needed=needed,
            remaining=remaining,
            upgrade_url=UPGRADE_URL,
        )
    if refusal:
        raise ApiError(
            429, "plan_limit", "The run would exceed the workspace plan limit", reason=refusal.value
        )
    if plan == "free" and settings.telephony_mode == "twilio" and agent.channel == "voice":
        await require_free_agent_slot(session, agent)


async def queue_run(
    session: AsyncSession,
    request: Request,
    agent: m.Agent,
    version: m.AgentVersion,
    scenarios: list[m.Scenario],
    estimate: s.RunEstimate,
    *,
    gauntlet_id: str | None,
    max_duration_ms: int,
    snapshots: list[dict[str, object]] | None = None,
    ctx: RequestContext | None = None,
    replays: list[tuple[str, str]] | None = None,
) -> m.Run:
    workspace_id = version.workspace_id
    run = await RunRepository(session, workspace_id).add(
        agent_version_id=version.id,
        gauntlet_id=gauntlet_id,
        scenario_id=None if gauntlet_id else scenarios[0].id,
        status="queued",
        budget=Decimal(estimate.budget_cents) / 100,
        estimated_cost=Decimal(estimate.estimated_cost_cents) / 100,
        judge_version="v1",
        max_call_seconds=max_duration_ms // 1000,
    )
    calls = CallRepository(session, workspace_id)
    call_ids = []
    for index, scenario in enumerate(scenarios):
        if snapshots is None:
            heckler = await get_heckler(
                session, workspace_id, scenario.heckler_id, include_deleted=True
            )
            if ctx is not None:
                require_heckler_features(ctx, heckler)
            snapshot = scenario_view(scenario).model_dump(mode="json")
            snapshot["heckler_name"] = heckler.name
            snapshot["heckler"] = s.Heckler.model_validate(heckler).model_dump(mode="json")
            if snapshot["truth_facts"]:
                snapshot["heckler"]["truth_facts"] = snapshot["truth_facts"]
        else:
            snapshot = snapshots[index].copy()
        snapshot["max_call_duration_ms"] = min(
            cast(int, snapshot["max_call_duration_ms"]),
            max_duration_ms,
        )
        snapshot["channel"] = agent.channel
        if agent.channel == "chat":
            snapshot["target_url"] = agent.chat_url
        else:
            snapshot["target_number"] = agent.phone_number
        snapshot["credit_billable"] = (
            agent.channel == "voice" and request.app.state.settings.telephony_mode == "twilio"
        )
        snapshot["simulated_agent_bug"] = agent.simulated_agent_bug
        snapshot["simulated_security_bug"] = agent.simulated_security_bug
        call = await calls.add(run_id=run.id, scenario_id=scenario.id, scenario_snapshot=snapshot)
        if replays is not None:
            locked_test_id, before_call_id = replays[index]
            await WorkspaceScopedRepository(session, workspace_id, m.Verification).add(
                locked_test_id=locked_test_id, before_call_id=before_call_id, after_call_id=call.id
            )
        call_ids.append(call.id)
    for call_id in call_ids:
        await enqueue(
            request.app.state.redis,
            "dial",
            workspace_id,
            call_id,
            queue=request.app.state.queue_name,
        )
    return run


def verdict_counts(calls: list[s.Call]) -> dict[m.VerdictOutcome, int]:
    counts = Counter(
        call.verdict
        for call in calls
        if call.status == m.CallStatus.DONE and call.verdict is not None
    )
    return {outcome: counts[outcome] for outcome in m.VerdictOutcome}


def pass_rate(counts: dict[m.VerdictOutcome, int]) -> float | None:
    passed = counts[m.VerdictOutcome.PASS]
    scored = passed + counts[m.VerdictOutcome.FAIL]
    return passed / scored if scored else None


async def calls_by_run(
    session: AsyncSession, workspace_id: str, run_ids: list[str]
) -> dict[str, list[s.Call]]:
    if not run_ids:
        return {}
    calls = await CallRepository(session, workspace_id).list(m.Call.run_id.in_(run_ids))
    grouped: dict[str, list[s.Call]] = defaultdict(list)
    for call in await call_views(session, workspace_id, calls):
        grouped[call.run_id].append(call)
    return grouped


async def run_views(session: AsyncSession, workspace_id: str, runs: list[m.Run]) -> list[s.Run]:
    if not runs:
        return []
    run_ids = [run.id for run in runs]
    versions = {
        version.id: version
        for version in await WorkspaceScopedRepository(session, workspace_id, m.AgentVersion).list(
            m.AgentVersion.id.in_({run.agent_version_id for run in runs})
        )
    }
    agents = {
        agent.id: agent
        for agent in await WorkspaceScopedRepository(session, workspace_id, m.Agent).list(
            m.Agent.id.in_({version.agent_id for version in versions.values()})
        )
    }
    grouped = await calls_by_run(session, workspace_id, run_ids)
    fixes = dict(
        (
            await session.execute(
                select(m.Call.run_id, func.count(m.Verification.id))
                .join(m.Verification, m.Verification.after_call_id == m.Call.id)
                .where(
                    m.Call.workspace_id == workspace_id,
                    m.Call.run_id.in_(run_ids),
                    m.Verification.workspace_id == workspace_id,
                    m.Verification.outcome == m.VerificationResult.FIX_VERIFIED,
                )
                .group_by(m.Call.run_id)
            )
        ).all()
    )
    items = []
    for run in runs:
        version = versions[run.agent_version_id]
        agent = agents[version.agent_id]
        calls = grouped.get(run.id, [])
        counts = verdict_counts(calls)
        samples = [lag for call in calls for lag in response_latencies(call.turns)["agent"]]
        items.append(
            s.Run(
                id=run.id,
                channel=cast(s.Channel, agent.channel),
                number=run.number,
                status=cast(s.RunStatus, run.status),
                agent_version_id=version.id,
                agent_version_label=version.label,
                agent_name=agent.name,
                agent_id=agent.id,
                gauntlet_id=run.gauntlet_id,
                scenario_id=run.scenario_id,
                budget_cents=round(run.budget * 100),
                estimated_cost_cents=round(run.estimated_cost * 100),
                actual_cost_cents=round(run.actual_cost * 100),
                max_call_duration_ms=run.max_call_seconds * 1000,
                judge_version=run.judge_version,
                created_at=run.created_at,
                pass_rate=pass_rate(counts),
                contradicted_count=sum(call.claim_counts.contradicted for call in calls),
                verdict_counts=counts,
                fixes_verified_count=fixes.get(run.id, 0),
                latency_p50_ms=round(median(samples)) if samples else None,
                latency_p95_ms=percentile(samples, 0.95),
                calls=list(calls),
            )
        )
    return items


async def run_view(session: AsyncSession, run: m.Run) -> s.Run:
    return (await run_views(session, run.workspace_id, [run]))[0]


@router.post(
    "/runs",
    operation_id="createRun",
    dependencies=[Depends(permit("test"))],
    responses=errors(403),
    response_model=s.RunSubmission,
)
async def create_run(
    body: s.RunCreate,
    request: Request,
    session: Session,
    ctx: Context,
) -> s.RunEstimate | s.Run:
    settings = cast(Settings, request.app.state.settings)
    workspace = await lock_workspace(session, ctx) if body.confirm else None
    agent, version, scenarios = await run_target(session, ctx, body)
    scenarios *= body.repeat
    cap_ms = min(body.max_call_duration_ms, MAX_CALL_SECONDS * 1000)
    durations = [min(cap_ms, scenario.max_length_seconds * 1000) for scenario in scenarios]
    estimate = estimate_run(settings, durations, body.budget_cents, agent.channel)
    if workspace is None:
        return estimate
    await admit(session, workspace, agent, estimate, settings, ctx.plan, durations)
    run = await queue_run(
        session,
        request,
        agent,
        version,
        scenarios,
        estimate,
        gauntlet_id=body.gauntlet_id,
        max_duration_ms=cap_ms,
        ctx=ctx,
    )
    return await run_view(session, run)


@router.get("/runs", operation_id="listRuns")
async def list_runs(
    session: Session,
    ctx: Context,
    cursor: Cursor = None,
    limit: Limit = 20,
) -> s.Page[s.RunSummary]:
    rows = await RunRepository(session, ctx.workspace_id).page(cursor, limit + 1)
    page, next_cursor = paginate(rows, limit)
    items = await run_views(session, ctx.workspace_id, page)
    return s.Page[s.RunSummary](items=list(items), next_cursor=next_cursor)


@router.get("/runs/{id}", operation_id="getRun")
async def get_run(id: s.Id, session: Session, ctx: Context) -> s.Run:
    return await run_view(session, await require(RunRepository(session, ctx.workspace_id), id))


@router.post(
    "/runs/{id}/cancel",
    operation_id="cancelRun",
    dependencies=[Depends(permit("test"))],
    responses=errors(403),
)
async def cancel_run(id: s.Id, request: Request, session: Session, ctx: Context) -> s.Run:
    settings: Settings = request.app.state.settings
    await lock_workspace(session, ctx)
    repo = RunRepository(session, ctx.workspace_id)
    run = await require(repo, id)
    if run.status not in ("done", "cancelled"):
        calls = CallRepository(session, ctx.workspace_id)
        rows = await calls.list(m.Call.run_id == id)
        events: list[s.RunEvent] = []
        for row in rows:
            call = await calls.get(row.id, lock=True)
            assert call is not None
            if call.status not in TERMINAL:
                if (
                    settings.telephony_mode == "twilio"
                    and call.scenario_snapshot.get("channel", "voice") == "voice"
                    and call.status in ACTIVE
                    and call.twilio_call_sid
                ):
                    await enqueue(
                        request.app.state.redis,
                        "hang_up_call",
                        ctx.workspace_id,
                        call.id,
                        queue=request.app.state.queue_name,
                    )
                call.status = m.CallStatus.CANCELLED
                call.ended_at = call.ended_at or datetime.now(UTC)
                events.append(s.CallStatusEvent(call_id=call.id, status=call.status))
        locked = await repo.get(id, lock=True)
        assert locked is not None
        run = locked
        if run.status != "done":
            run.status = "cancelled"
            events.extend(
                [
                    s.RunProgressEvent(run_id=id, completed_calls=len(rows), total_calls=len(rows)),
                    s.RunDoneEvent(run_id=id, status="cancelled"),
                ]
            )
            await publish(
                request.app.state.redis,
                ctx.workspace_id,
                id,
                events,
                prefix=settings.redis_key_prefix,
            )
    return await run_view(session, run)


def event_sequence(run: s.Run) -> list[s.RunEvent]:
    result: list[s.RunEvent] = []
    completed = 0
    for call in run.calls:
        result.append(s.CallStatusEvent(call_id=call.id, status=call.status))
        if call.verdict is not None:
            result.append(
                s.CallVerdictEvent(
                    call_id=call.id, verdict=call.verdict, claim_counts=call.claim_counts
                )
            )
        if call.status in TERMINAL:
            completed += 1
        result.append(
            s.RunProgressEvent(run_id=run.id, completed_calls=completed, total_calls=len(run.calls))
        )
    if run.status in ("done", "cancelled"):
        result.append(s.RunDoneEvent(run_id=run.id, status=run.status))
    return result


@router.get(
    "/runs/{id}/events",
    operation_id="streamRunEvents",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {"schema": {"type": "string"}}}}},
    openapi_extra={
        "x-event-schema": {key: value for key, value in EVENT_SCHEMA.items() if key != "$defs"}
    },
)
async def stream_events(
    id: s.Id, request: Request, session: Session, ctx: Context
) -> StreamingResponse:
    run = await get_run(id, session, ctx)
    redis: ArqRedis = request.app.state.redis
    channel = run_channel(ctx.workspace_id, id, request.app.state.settings.redis_key_prefix)
    adapter = TypeAdapter[s.RunEvent](s.RunEvent)

    async def events() -> AsyncIterator[str]:
        cursor = "-"
        async with redis.pubsub() as subscription:
            await subscription.subscribe(channel)
            while True:
                entries = await redis.xrange(channel, min=cursor)
                if entries:
                    for sequence, fields in entries:
                        event = adapter.validate_json(fields[b"event"])
                        if event.type == "run.done":
                            # A publisher holds this run lock until its DB transaction commits.
                            async with request.app.state.sessions.begin() as check_session:
                                await RunRepository(check_session, ctx.workspace_id).get(
                                    id, lock=True
                                )
                        key = sequence.decode()
                        yield f"id: {key}\nevent: {event.type}\ndata: {event.model_dump_json()}\n\n"
                        cursor = f"({key}"
                        if event.type == "run.done":
                            return
                elif cursor == "-":
                    for event in event_sequence(run):
                        yield f"event: {event.type}\ndata: {event.model_dump_json()}\n\n"
                    if run.status in ("done", "cancelled"):
                        return
                    cursor = "0-0"
                if (
                    await subscription.get_message(ignore_subscribe_messages=True, timeout=10)
                    is None
                ):
                    yield ": keep-alive\n\n"

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@test_calls.post(
    "/agents/{id}/test-call",
    operation_id="testAgentCall",
    dependencies=[Depends(permit("test"))],
    responses=errors(403),
    status_code=202,
)
async def test_agent_call(
    id: s.Id,
    body: s.TestCallRequest,
    request: Request,
    session: Session,
    ctx: Context,
) -> s.TestCall:
    settings = cast(Settings, request.app.state.settings)
    workspace = await lock_workspace(session, ctx)
    agent = await require(AgentRepository(session, ctx.workspace_id), id)
    cap_ms = min(body.max_call_duration_ms, MAX_CALL_SECONDS * 1000)
    estimate = estimate_run(settings, [cap_ms], body.budget_cents, agent.channel)
    await admit(session, workspace, agent, estimate, settings, ctx.plan, [cap_ms])
    versions = await WorkspaceScopedRepository(session, workspace.id, m.AgentVersion).list(
        m.AgentVersion.agent_id == id
    )
    if not versions:
        raise ApiError(422, "validation_error", "Create an agent version before testing")
    gauntlet = await WorkspaceScopedRepository(session, workspace.id, m.Gauntlet).add(
        agent_id=id, name="Connection check"
    )
    scenario = await save_scenario(
        session,
        gauntlet.workspace_id,
        s.ScenarioCreate(
            title="Connection check",
            heckler_id=f"hkl_{1:026d}",
            identity=s.Identity(
                name="Taylor Example", backstory="Synthetic caller checking the connection."
            ),
            goal="Check whether the agent answers.",
            expected_behaviour="Answer the call.",
            pass_criteria=["Answer the call."],
            fail_conditions=["The call does not connect."],
            severity=m.Severity.LOW,
            max_call_duration_ms=cap_ms,
        ),
        gauntlet_id=gauntlet.id,
    )
    snapshot = scenario_view(scenario).model_dump(mode="json")
    snapshot.update(connection_check=True, heckler_name="The Straight Shooter")
    run = await queue_run(
        session,
        request,
        agent,
        versions[-1],
        [scenario],
        estimate,
        gauntlet_id=None,
        max_duration_ms=cap_ms,
        snapshots=[snapshot],
    )
    calls = await CallRepository(session, workspace.id).list(m.Call.run_id == run.id)
    return s.TestCall(id=calls[0].id, agent_id=id, status=calls[0].status)


@test_calls.get("/agents/{id}/test-call/{call_id}", operation_id="getAgentTestCall")
async def get_agent_test_call(
    id: s.Id, call_id: s.Id, session: Session, ctx: Context
) -> s.TestCall:
    call = await require(CallRepository(session, ctx.workspace_id), call_id)
    run = await require(RunRepository(session, ctx.workspace_id), call.run_id)
    version = await require(
        WorkspaceScopedRepository(session, ctx.workspace_id, m.AgentVersion),
        run.agent_version_id,
    )
    if version.agent_id != id or not call.scenario_snapshot.get("connection_check"):
        raise missing("Test call")
    answered = True if call.started_at else False if call.status in TERMINAL else None
    return s.TestCall(id=call.id, agent_id=id, status=call.status, answered=answered)
