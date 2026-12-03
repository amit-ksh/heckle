"""Run estimates, admission, persistence, and the v0 event stream."""

import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from decimal import Decimal
from typing import cast

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from pydantic import TypeAdapter
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from heckle.api import fixtures
from heckle.api import schemas as s
from heckle.api.auth import Context, RequestContext
from heckle.api.call_data import call_view
from heckle.api.common import Cursor, Limit, lock_workspace, paginate, require
from heckle.api.dependencies import Session
from heckle.api.errors import ApiError, errors, missing
from heckle.api.gauntlets import get_heckler, save_scenario, scenario_view
from heckle.core.config import Settings
from heckle.domain import models as m
from heckle.domain.admission import AdmissionContext, DialPlan, Refusal, check_can_dial
from heckle.domain.repo import (
    AgentRepository,
    CallRepository,
    RunRepository,
    WorkspaceScopedRepository,
)

router = APIRouter(tags=["runs"], responses=errors(401, 403, 404, 409, 422, 429, 503))
test_calls = APIRouter(tags=["agents"], responses=errors(401, 403, 404, 422, 429, 503))
_ACTIVE = (m.CallStatus.QUEUED, m.CallStatus.DIALING, m.CallStatus.IN_CALL)
_TERMINAL = (
    m.CallStatus.DONE,
    m.CallStatus.NO_ANSWER,
    m.CallStatus.COULDNT_CONNECT,
    m.CallStatus.TIMED_OUT,
    m.CallStatus.CANCELLED,
    m.CallStatus.INTERRUPTED_BY_INFRA,
)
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
    if gauntlet_id is not None and (await require(gauntlets, gauntlet_id)).agent_id != agent.id:
        raise ApiError(422, "validation_error", "The run target belongs to a different agent")
    if not selected:
        raise ApiError(422, "validation_error", "The run target has no scenarios")
    return agent, version, selected


def estimate_run(
    settings: Settings,
    durations_ms: list[int],
    budget_cents: int,
) -> s.RunEstimate:
    duration = sum(durations_ms)
    cents = (duration * settings.estimated_cents_per_minute + 59_999) // 60_000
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
) -> None:
    month = datetime.now(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    call_cap_ms = func.coalesce(
        m.Call.scenario_snapshot["max_call_duration_ms"].as_integer(),
        m.Run.max_call_seconds * 1000,
    )
    active_calls, reserved_ms = (
        await session.execute(
            select(func.count(m.Call.id), func.coalesce(func.sum(call_cap_ms), 0))
            .join(m.Run, (m.Run.id == m.Call.run_id) & (m.Run.workspace_id == m.Call.workspace_id))
            .where(m.Call.workspace_id == workspace.id, m.Call.status.in_(_ACTIVE)),
        )
    ).one()
    used = await session.scalar(
        select(func.coalesce(func.sum(m.CostLedger.twilio_minutes), 0)).where(
            m.CostLedger.workspace_id == workspace.id,
            m.CostLedger.created_at >= month,
        )
    )
    recorded = (
        select(m.CostLedger.id)
        .where(
            m.CostLedger.workspace_id == workspace.id,
            m.CostLedger.call_id == m.Call.id,
            m.CostLedger.created_at >= month,
        )
        .exists()
    )
    unrecorded_seconds = await session.scalar(
        select(
            func.coalesce(
                func.sum(
                    func.extract(
                        "epoch",
                        m.Call.ended_at - func.greatest(m.Call.started_at, month),
                    )
                ),
                0,
            )
        ).where(
            m.Call.workspace_id == workspace.id,
            m.Call.started_at.is_not(None),
            m.Call.ended_at >= month,
            m.Call.status.not_in(_ACTIVE),
            ~recorded,
        )
    )
    ctx = AdmissionContext(
        workspace_id=workspace.id,
        concurrent_calls=int(
            workspace.limits.get("concurrent_calls", settings.free_concurrent_calls)
        ),
        active_calls=active_calls,
        monthly_minutes=int(workspace.limits.get("monthly_minutes", settings.free_monthly_minutes)),
        used_minutes=Decimal(used or 0)
        + Decimal(unrecorded_seconds or 0) / 60
        + Decimal(reserved_ms) / 60_000,
    )
    dial = DialPlan(
        calls=estimate.call_count,
        minutes=Decimal(estimate.estimated_duration_ms) / 60_000,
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
    if refusal:
        raise ApiError(
            429, "plan_limit", "The run would exceed the workspace plan limit", reason=refusal.value
        )


async def queue_run(
    session: AsyncSession,
    version: m.AgentVersion,
    scenarios: list[m.Scenario],
    estimate: s.RunEstimate,
    *,
    gauntlet_id: str | None,
    max_duration_ms: int,
    snapshots: list[dict[str, object]] | None = None,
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
    for index, scenario in enumerate(scenarios):
        if snapshots is None:
            heckler = await get_heckler(session, workspace_id, scenario.heckler_id)
            snapshot = scenario_view(scenario).model_dump(mode="json")
            snapshot["heckler_name"] = heckler.name
            snapshot["heckler"] = s.Heckler.model_validate(heckler).model_dump(mode="json")
        else:
            snapshot = snapshots[index].copy()
        snapshot["max_call_duration_ms"] = min(
            cast(int, snapshot["max_call_duration_ms"]),
            max_duration_ms,
        )
        await calls.add(run_id=run.id, scenario_id=scenario.id, scenario_snapshot=snapshot)
    return run


async def run_summary(session: AsyncSession, run: m.Run) -> s.RunSummary:
    version = await require(
        WorkspaceScopedRepository(session, run.workspace_id, m.AgentVersion),
        run.agent_version_id,
    )
    agent = await require(AgentRepository(session, run.workspace_id), version.agent_id)
    return s.RunSummary(
        id=run.id,
        number=None,
        status=cast(s.RunStatus, run.status),
        agent_version_id=version.id,
        agent_version_label=version.label,
        agent_name=agent.name,
        gauntlet_id=run.gauntlet_id,
        scenario_id=run.scenario_id,
        budget_cents=round(run.budget * 100),
        estimated_cost_cents=round(run.estimated_cost * 100),
        actual_cost_cents=round(run.actual_cost * 100),
        max_call_duration_ms=run.max_call_seconds * 1000,
        judge_version=run.judge_version,
        created_at=run.created_at,
    )


async def run_view(session: AsyncSession, run: m.Run) -> s.Run:
    summary = await run_summary(session, run)
    calls = await CallRepository(session, run.workspace_id).list(m.Call.run_id == run.id)
    return s.Run(**summary.model_dump(), calls=[await call_view(session, call) for call in calls])


@router.post("/runs", operation_id="createRun", response_model=s.RunSubmission)
async def create_run(
    body: s.RunCreate,
    request: Request,
    session: Session,
    ctx: Context,
) -> s.RunEstimate | s.Run:
    settings = cast(Settings, request.app.state.settings)
    workspace = await lock_workspace(session, ctx) if body.confirm else None
    agent, version, scenarios = await run_target(session, ctx, body)
    durations = [
        min(body.max_call_duration_ms, scenario.max_length_seconds * 1000) for scenario in scenarios
    ]
    estimate = estimate_run(settings, durations, body.budget_cents)
    if workspace is None:
        return estimate
    await admit(session, workspace, agent, estimate, settings)
    run = await queue_run(
        session,
        version,
        scenarios,
        estimate,
        gauntlet_id=body.gauntlet_id,
        max_duration_ms=body.max_call_duration_ms,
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
    items = [await run_summary(session, row) for row in rows]
    if cursor is None or cursor < fixtures.RUN.id:
        items.append(s.RunSummary.model_validate(fixtures.RUN.model_dump()))
    items, next_cursor = paginate(items, limit)
    return s.Page[s.RunSummary](items=items, next_cursor=next_cursor)


@router.get("/runs/{id}", operation_id="getRun")
async def get_run(id: s.Id, session: Session, ctx: Context) -> s.Run:
    if id == fixtures.RUN_ID:
        return fixtures.RUN
    return await run_view(session, await require(RunRepository(session, ctx.workspace_id), id))


@router.post("/runs/{id}/cancel", operation_id="cancelRun")
async def cancel_run(id: s.Id, session: Session, ctx: Context) -> s.Run:
    if id == fixtures.RUN_ID:
        return fixtures.RUN.model_copy(update={"status": "cancelled"})
    await lock_workspace(session, ctx)
    repo = RunRepository(session, ctx.workspace_id)
    run = await require(repo, id)
    if run.status not in ("done", "cancelled"):
        calls = CallRepository(session, ctx.workspace_id)
        for call in await calls.list(m.Call.run_id == id, m.Call.status.in_(_ACTIVE)):
            await calls.update(call.id, status=m.CallStatus.CANCELLED, ended_at=datetime.now(UTC))
        updated = await repo.update(id, status="cancelled")
        assert updated is not None
        run = updated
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
        if call.status in _TERMINAL:
            completed += 1
        result.append(
            s.RunProgressEvent(run_id=run.id, completed_calls=completed, total_calls=len(run.calls))
        )
    if run.id == fixtures.RUN_ID:
        call_id = run.calls[3].id
        result.extend(
            [
                s.CallStatusEvent(call_id=call_id, status=m.CallStatus.DONE),
                s.CallVerdictEvent(
                    call_id=call_id,
                    verdict=m.VerdictOutcome.INCONCLUSIVE,
                    claim_counts=s.ClaimCounts(),
                ),
                s.RunProgressEvent(
                    run_id=run.id, completed_calls=len(run.calls), total_calls=len(run.calls)
                ),
                s.RunDoneEvent(run_id=run.id, status="done"),
            ]
        )
    elif run.status in ("done", "cancelled"):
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
async def stream_events(id: s.Id, session: Session, ctx: Context) -> StreamingResponse:
    run = await get_run(id, session, ctx)

    async def events() -> AsyncIterator[str]:
        for sequence, event in enumerate(event_sequence(run), 1):
            yield f"id: {sequence}\nevent: {event.type}\ndata: {event.model_dump_json()}\n\n"
            if id == fixtures.RUN_ID:
                await asyncio.sleep(0.05)

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@test_calls.post("/agents/{id}/test-call", operation_id="testAgentCall", status_code=202)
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
    estimate = estimate_run(settings, [body.max_call_duration_ms], body.budget_cents)
    await admit(session, workspace, agent, estimate, settings)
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
            heckler_id=fixtures.fixture_id("hkl", 1),
            identity=s.Identity(
                name="Taylor Example", backstory="Synthetic caller checking the connection."
            ),
            goal="Check whether the agent answers.",
            expected_behaviour="Answer the call.",
            pass_criteria=["Answer the call."],
            fail_conditions=["The call does not connect."],
            severity=m.Severity.LOW,
            max_call_duration_ms=body.max_call_duration_ms,
        ),
        gauntlet_id=gauntlet.id,
    )
    run = await queue_run(
        session,
        versions[-1],
        [scenario],
        estimate,
        gauntlet_id=None,
        max_duration_ms=body.max_call_duration_ms,
    )
    calls = await CallRepository(session, workspace.id).list(m.Call.run_id == run.id)
    return s.TestCall(id=calls[0].id, agent_id=id, status=calls[0].status)
