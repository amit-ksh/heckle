"""Heckler library and editable gauntlets."""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from arq.jobs import Job, JobResult
from fastapi import APIRouter, Depends, Request, Response
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from heckle.api import schemas as s
from heckle.api.auth import Context, RequestContext, permit
from heckle.api.common import Cursor, Limit, lock_workspace, paginate, require
from heckle.api.dependencies import Session
from heckle.api.errors import RATE_LIMIT_RESPONSE, ApiError, RateLimited, errors, missing
from heckle.api.permissions import require_feature
from heckle.core.config import Settings
from heckle.core.ids import new_id
from heckle.domain import models as m
from heckle.domain.repo import AgentRepository, WorkspaceScopedRepository
from heckle.domain.seed import (
    BOOKING_PROFILES,
    SECURITY_HECKLER_IDS,
    STARTER_HECKLER_IDS,
    seed_starter_hecklers,
)
from heckle.gateway.events import CallLog, Event
from heckle.gateway.heckler import PersonaId, configured_heckler
from heckle.gateway.relay import RelayOptions, run_session
from heckle.telephony.simulated import BookingRelay
from heckle.tools.fake_agent import BookingAgent
from heckle.workers.costs import record_preview_cost
from heckle.workers.errors import JobError
from heckle.workers.queue import enqueue, job_key

hecklers = APIRouter(tags=["hecklers"], responses=errors(401, 403, 404, 422, 503))
gauntlets = APIRouter(tags=["gauntlets"], responses=errors(401, 403, 404, 409, 422, 503))


async def get_heckler(
    session: AsyncSession,
    workspace_id: str,
    id: str,
    *,
    include_deleted: bool = False,
) -> m.Heckler:
    custom = await WorkspaceScopedRepository(session, workspace_id, m.Heckler).get(id)
    if custom is not None and (include_deleted or custom.deleted_at is None):
        return custom
    library = WorkspaceScopedRepository(session, m.LIBRARY_WORKSPACE_ID, m.Heckler)
    row = await library.get(id)
    if (row is None and id in STARTER_HECKLER_IDS) or (
        row is not None
        and not row.profile
        and any(id == f"hkl_{key:026d}" for key in BOOKING_PROFILES)
    ):
        await seed_starter_hecklers(session)
        if row is None:
            row = await library.get(id)
        else:
            await session.refresh(row)
    if row is None:
        raise missing("Heckler")
    return row


def require_heckler_features(ctx: RequestContext, heckler: m.Heckler) -> None:
    if not heckler.is_library:
        require_feature(ctx.features, "custom_hecklers")
    if heckler.id in SECURITY_HECKLER_IDS or heckler.profile.get("category") == "security":
        require_feature(ctx.features, "security_pack")


@hecklers.get("/hecklers", operation_id="listHecklers")
async def list_hecklers(
    session: Session,
    ctx: Context,
    cursor: Cursor = None,
    limit: Limit = 20,
) -> s.Page[s.Heckler]:
    library = WorkspaceScopedRepository(session, m.LIBRARY_WORKSPACE_ID, m.Heckler)
    if await library.get(max(STARTER_HECKLER_IDS)) is None:
        await seed_starter_hecklers(session)
    rows, next_cursor = paginate(
        await library.page(cursor, limit + 1)
        + await WorkspaceScopedRepository(session, ctx.workspace_id, m.Heckler).page(
            cursor, limit + 1, m.Heckler.deleted_at.is_(None)
        ),
        limit,
    )
    return s.Page[s.Heckler](
        items=[s.Heckler.model_validate(row) for row in rows], next_cursor=next_cursor
    )


_LEGACY_FIELDS = {"name", "attitude", "what_it_tests", "traits", "behaviour_rules"}
_VOICES = (
    s.HecklerVoice(id="en-US-Wavenet-D", name="WaveNet D"),
    s.HecklerVoice(id="en-US-Wavenet-F", name="WaveNet F"),
)


async def heckler_fields(
    session: Session,
    workspace_id: str,
    overrides: dict[str, Any],
    *,
    ctx: RequestContext | None = None,
) -> dict[str, Any]:
    values: dict[str, Any] = {}
    base_id = overrides.get("base_heckler_id")
    if base_id:
        base = await get_heckler(session, workspace_id, base_id)
        if not base.is_library:
            raise ApiError(422, "validation_error", "The base heckler must be a library heckler")
        if ctx is not None:
            require_heckler_features(ctx, base)
        values = s.Heckler.model_validate(base).model_dump(
            mode="json", exclude={"id", "created_at", "is_library"}
        )
    values.update(overrides | {"dials": values.get("dials", {}) | overrides.get("dials", {})})
    try:
        resolved = s.Heckler.model_validate(
            values | {"id": new_id("hkl"), "is_library": False, "created_at": datetime.now(UTC)}
        ).model_dump(mode="json")
    except ValidationError as exc:
        raise ApiError(
            422,
            "validation_error",
            "Provide valid heckler fields or select a library base",
            fields=[str(issue["loc"][0]) for issue in exc.errors() if issue["loc"]],
        ) from exc
    if ctx is not None and resolved["category"] == "security":
        require_feature(ctx.features, "security_pack")
    return {key: resolved[key] for key in _LEGACY_FIELDS} | {
        "profile": {key: resolved[key] for key in s.HecklerProfile.model_fields}
        | {"overrides": overrides},
    }


@hecklers.get("/hecklers/voices", operation_id="listHecklerVoices")
async def list_heckler_voices(ctx: Context) -> list[s.HecklerVoice]:
    return list(_VOICES)


@hecklers.post(
    "/hecklers",
    operation_id="createHeckler",
    dependencies=[Depends(permit("test", "custom_hecklers"))],
    status_code=201,
)
async def create_heckler(
    body: s.HecklerCreate | s.HecklerFromBase,
    session: Session,
    ctx: Context,
) -> s.Heckler:
    fields = await heckler_fields(
        session, ctx.workspace_id, body.model_dump(mode="json", exclude_unset=True), ctx=ctx
    )
    row = await WorkspaceScopedRepository(session, ctx.workspace_id, m.Heckler).add(**fields)
    return s.Heckler.model_validate(row)


async def mutable_heckler(id: str, session: Session, ctx: Context) -> m.Heckler:
    row = await get_heckler(session, ctx.workspace_id, id)
    if row.is_library:
        raise ApiError(403, "forbidden", "Library hecklers are immutable")
    require_heckler_features(ctx, row)
    locked = await WorkspaceScopedRepository(session, ctx.workspace_id, m.Heckler).get(
        id, lock=True
    )
    if locked is None or locked.deleted_at is not None:
        raise missing("Heckler")
    return locked


@hecklers.patch(
    "/hecklers/{id}", operation_id="updateHeckler", dependencies=[Depends(permit("test"))]
)
async def update_heckler(
    id: s.Id, body: s.HecklerUpdate, session: Session, ctx: Context
) -> s.Heckler:
    row = await mutable_heckler(id, session, ctx)
    previous = row.profile.get("overrides")
    if previous is None:
        previous = s.Heckler.model_validate(row).model_dump(mode="json", include=_LEGACY_FIELDS)
    changes = body.model_dump(mode="json", exclude_unset=True)
    if "dials" in changes:
        changes["dials"] = previous.get("dials", {}) | changes["dials"]
    fields = await heckler_fields(session, ctx.workspace_id, previous | changes, ctx=ctx)
    for key, value in fields.items():
        setattr(row, key, value)
    return s.Heckler.model_validate(row)


@hecklers.delete(
    "/hecklers/{id}",
    operation_id="deleteHeckler",
    status_code=204,
    dependencies=[Depends(permit("test"))],
)
async def delete_heckler(id: s.Id, session: Session, ctx: Context) -> Response:
    row = await mutable_heckler(id, session, ctx)
    row.deleted_at = datetime.now(UTC)
    await WorkspaceScopedRepository(session, ctx.workspace_id, m.AuditLog).add(
        actor=ctx.member_id,
        action="heckler.deleted",
        target=id,
    )
    return Response(status_code=204)


@hecklers.post(
    "/hecklers/{id}/preview",
    operation_id="previewHeckler",
    dependencies=[Depends(permit("test"))],
    responses={429: RATE_LIMIT_RESPONSE},
)
async def preview_heckler(
    id: s.Id,
    request: Request,
    session: Session,
    ctx: Context,
    body: s.HecklerPreviewRequest | None = None,
) -> s.HecklerPreview:
    heckler = await get_heckler(session, ctx.workspace_id, id)
    require_heckler_features(ctx, heckler)
    profile = s.Heckler.model_validate(heckler)
    settings: Settings = request.app.state.settings
    key = f"{settings.redis_key_prefix}heckle:preview:{ctx.workspace_id}"
    async with request.app.state.redis.pipeline() as pipe:
        count, _, ttl = await pipe.incr(key).expire(key, 60, nx=True).ttl(key).execute()
    if count > 10:
        raise RateLimited("Preview limit exceeded for this workspace", max(1, ttl))

    events: list[Event] = []

    async def capture(call_id: str, event: Event) -> None:
        events.append(event)

    preview_id = new_id("prv")
    log = CallLog(Path("runs"), preview_id, (capture,), save_file=False)
    config = configured_heckler({"heckler": profile.model_dump(mode="json")})
    persona: PersonaId = "interrupter" if profile.traits.interruptions else "mind_changer"
    relay = BookingRelay(
        BookingAgent(simulated_security_bug=bool(body and body.simulated_security_bug)),
        bool(config.dials.interruption_rate) if config else persona == "interrupter",
        configured=config is not None,
    )
    await run_session(
        relay,
        settings,
        persona,
        log,
        RelayOptions(
            max_seconds=25,
            simulated=True,
            heckler=config,
            exchange_limit=3,
        ),
    )
    await record_preview_cost(session, ctx.workspace_id, settings, preview_id, profile.id, events)

    turns: list[s.TranscriptTurn] = []
    pending: list[Event] = []
    changes: list[s.TruthChange] = []
    for event in events:
        if event.type == "truth_change":
            pending.append(event)
        elif event.type == "turn":
            turn = s.TranscriptTurn(id=new_id("trn"), **event.data)
            turns.append(turn)
            if turn.speaker == "heckler":
                changes.extend(
                    s.TruthChange(
                        turn_id=turn.id,
                        field=change.data["field"],
                        before=change.data["from"],
                        after=change.data["to"],
                        offset_ms=change.offset_ms,
                    )
                    for change in pending
                )
                pending.clear()
    return s.HecklerPreview(turns=turns, truth_changes=changes)


def scenario_view(scenario: m.Scenario) -> s.Scenario:
    details = scenario.details
    identity = details.get("identity", {})
    return s.Scenario(
        id=scenario.id,
        gauntlet_id=scenario.gauntlet_id,
        heckler_id=scenario.heckler_id,
        severity=scenario.severity,
        max_call_duration_ms=scenario.max_length_seconds * 1000,
        title=details.get("title", "Scenario"),
        identity=s.Identity(
            name=identity.get("name", "Taylor Example"),
            backstory=identity.get("backstory", "Synthetic caller."),
        ),
        goal=details.get("goal", "Complete the scenario."),
        expected_behaviour=details.get("expected_behaviour", "Complete the requested task."),
        pass_criteria=details.get("pass_criteria", ["Complete the requested task."]),
        fail_conditions=details.get("fail_conditions", ["Do not complete the requested task."]),
        required_steps=details.get("required_steps", []),
        claims_to_watch_for=details.get("claims_to_watch_for", []),
        truth_facts=details.get("truth_facts", []),
    )


async def gauntlet_view(session: AsyncSession, gauntlet: m.Gauntlet) -> s.Gauntlet:
    scenarios = await WorkspaceScopedRepository(session, gauntlet.workspace_id, m.Scenario).list(
        m.Scenario.gauntlet_id == gauntlet.id,
    )
    return s.Gauntlet(
        id=gauntlet.id,
        name=gauntlet.name,
        agent_id=gauntlet.agent_id,
        created_at=gauntlet.created_at,
        scenarios=[scenario_view(scenario) for scenario in scenarios],
        generation_status=cast(s.GenerationStatus, gauntlet.generation_status),
        generation_error=gauntlet.generation_error,
    )


async def save_scenario(
    session: AsyncSession,
    workspace_id: str,
    body: s.ScenarioCreate,
    *,
    ctx: RequestContext | None = None,
    id: str | None = None,
    gauntlet_id: str | None = None,
) -> m.Scenario:
    repo = WorkspaceScopedRepository(session, workspace_id, m.Scenario)
    existing = await repo.get(id) if id else None
    heckler = await get_heckler(
        session,
        workspace_id,
        body.heckler_id,
        include_deleted=bool(existing and existing.heckler_id == body.heckler_id),
    )
    if ctx is not None:
        require_heckler_features(ctx, heckler)
    fields = dict(
        heckler_id=heckler.id,
        heckler_workspace_id=heckler.workspace_id,
        severity=body.severity,
        max_length_seconds=body.max_call_duration_ms // 1000,
        details=body.model_dump(
            mode="json", exclude={"heckler_id", "severity", "max_call_duration_ms"}
        ),
    )
    if id is None:
        return await repo.add(gauntlet_id=gauntlet_id, **fields)
    row = await repo.update(id, **fields)
    if row is None:
        raise missing("Scenario")
    return row


@gauntlets.post(
    "/agents/{id}/gauntlets:generate",
    operation_id="generateGauntlet",
    dependencies=[Depends(permit("test"))],
    status_code=201,
)
async def generate_gauntlet(
    id: s.Id,
    body: s.GauntletGenerate,
    request: Request,
    session: Session,
    ctx: Context,
) -> s.Gauntlet:
    if body.focus in ("security", "mixed"):
        require_feature(ctx.features, "security_pack")
    await lock_workspace(session, ctx)
    await require(AgentRepository(session, ctx.workspace_id), id)
    gauntlet = await WorkspaceScopedRepository(session, ctx.workspace_id, m.Gauntlet).add(
        agent_id=id,
        name="Security basics"
        if body.focus == "security" and "name" not in body.model_fields_set
        else body.name,
        generation_status="queued",
    )
    await enqueue(
        request.app.state.redis,
        "generate",
        ctx.workspace_id,
        gauntlet.id,
        body.scenario_count,
        body.focus,
        "custom_hecklers" in ctx.features,
        queue=request.app.state.queue_name,
    )
    return await gauntlet_view(session, gauntlet)


@gauntlets.get("/gauntlets", operation_id="listGauntlets")
async def list_gauntlets(
    session: Session,
    ctx: Context,
    agent_id: s.Id | None = None,
    cursor: Cursor = None,
    limit: Limit = 20,
) -> s.Page[s.Gauntlet]:
    connection_check = (
        select(m.Scenario.id)
        .join(m.Call, m.Call.scenario_id == m.Scenario.id)
        .where(
            m.Scenario.workspace_id == ctx.workspace_id,
            m.Scenario.gauntlet_id == m.Gauntlet.id,
            m.Call.workspace_id == ctx.workspace_id,
            m.Call.scenario_snapshot["connection_check"].as_boolean().is_(True),
        )
        .exists()
    )
    filters = [~connection_check]
    if agent_id is not None:
        await require(AgentRepository(session, ctx.workspace_id), agent_id)
        filters.append(m.Gauntlet.agent_id == agent_id)
    repo = WorkspaceScopedRepository(session, ctx.workspace_id, m.Gauntlet)
    rows, next_cursor = paginate(await repo.page(cursor, limit + 1, *filters), limit)
    return s.Page[s.Gauntlet](
        items=[await gauntlet_view(session, row) for row in rows], next_cursor=next_cursor
    )


@gauntlets.get("/gauntlets/{id}", operation_id="getGauntlet")
async def get_gauntlet(id: s.Id, session: Session, ctx: Context) -> s.Gauntlet:
    repo = WorkspaceScopedRepository(session, ctx.workspace_id, m.Gauntlet)
    return await gauntlet_view(session, await require(repo, id))


@gauntlets.patch(
    "/gauntlets/{id}", operation_id="updateGauntlet", dependencies=[Depends(permit("test"))]
)
async def update_gauntlet(
    id: s.Id,
    body: s.GauntletUpdate,
    session: Session,
    ctx: Context,
) -> s.Gauntlet:
    row = await WorkspaceScopedRepository(session, ctx.workspace_id, m.Gauntlet).update(
        id, name=body.name
    )
    if row is None:
        raise missing("Gauntlet")
    return await gauntlet_view(session, row)


@gauntlets.post(
    "/gauntlets/{id}/scenarios",
    operation_id="createScenario",
    dependencies=[Depends(permit("test"))],
    status_code=201,
    description="Create a scenario in the gauntlet identified by id.",
)
async def create_scenario(
    id: s.Id,
    body: s.ScenarioCreate,
    session: Session,
    ctx: Context,
) -> s.Scenario:
    await lock_workspace(session, ctx)
    gauntlet = await require(WorkspaceScopedRepository(session, ctx.workspace_id, m.Gauntlet), id)
    return scenario_view(
        await save_scenario(session, ctx.workspace_id, body, ctx=ctx, gauntlet_id=gauntlet.id)
    )


@gauntlets.patch(
    "/scenarios/{id}", operation_id="updateScenario", dependencies=[Depends(permit("test"))]
)
async def update_scenario(
    id: s.Id,
    body: s.ScenarioUpdate,
    session: Session,
    ctx: Context,
) -> s.Scenario:
    await lock_workspace(session, ctx)
    scenario = await require(WorkspaceScopedRepository(session, ctx.workspace_id, m.Scenario), id)
    if scenario.details.get("import_source"):
        raise ApiError(409, "conflict", "Draft a scenario from the import before editing it")
    fields = scenario_view(scenario).model_dump(exclude={"id", "gauntlet_id"})
    fields.update(body.model_dump(exclude_none=True))
    return scenario_view(
        await save_scenario(
            session, ctx.workspace_id, s.ScenarioCreate.model_validate(fields), ctx=ctx, id=id
        )
    )


@gauntlets.delete(
    "/scenarios/{id}",
    operation_id="deleteScenario",
    dependencies=[Depends(permit("test"))],
    status_code=204,
)
async def delete_scenario(id: s.Id, session: Session, ctx: Context) -> Response:
    await lock_workspace(session, ctx)
    scenario = await require(WorkspaceScopedRepository(session, ctx.workspace_id, m.Scenario), id)
    try:
        async with session.begin_nested():
            await session.delete(scenario)
            await session.flush()
    except IntegrityError as exc:
        raise ApiError(409, "conflict", "This scenario is referenced by a run") from exc
    await WorkspaceScopedRepository(session, ctx.workspace_id, m.AuditLog).add(
        actor=ctx.member_id,
        action="scenario.deleted",
        target=id,
    )
    return Response(status_code=204)


@gauntlets.post(
    "/scenarios/{id}/regenerate",
    operation_id="regenerateScenario",
    dependencies=[Depends(permit("test"))],
    status_code=202,
)
async def regenerate_scenario(
    id: s.Id, request: Request, session: Session, ctx: Context
) -> s.ScenarioRegeneration:
    scenario = await require(WorkspaceScopedRepository(session, ctx.workspace_id, m.Scenario), id)
    if scenario.details.get("import_source"):
        raise ApiError(409, "conflict", "Draft a scenario from the import before editing it")
    require_heckler_features(
        ctx, await get_heckler(session, ctx.workspace_id, scenario.heckler_id, include_deleted=True)
    )
    job_id = new_id("job")
    await enqueue(
        request.app.state.redis,
        "regenerate",
        ctx.workspace_id,
        id,
        scenario.updated_at,
        queue=request.app.state.queue_name,
        attempt=job_id,
    )
    return s.ScenarioRegeneration(job_id=job_id, status="queued")


@gauntlets.get(
    "/scenarios/{id}/regenerate/{job_id}",
    operation_id="getScenarioRegeneration",
    description="Get the state of a regeneration job and its updated scenario when ready.",
)
async def get_scenario_regeneration(
    id: s.Id, job_id: s.Id, request: Request, ctx: Context
) -> s.ScenarioRegeneration:
    job = Job(
        job_key("regenerate", ctx.workspace_id, id, job_id, queue=request.app.state.queue_name),
        request.app.state.redis,
        _queue_name=f"{request.app.state.queue_name}:analysis",
    )
    info = await job.info()
    if info is None:
        raise missing("Scenario regeneration")
    if isinstance(info, JobResult):
        if info.success and info.result is not None:
            return s.ScenarioRegeneration(
                job_id=job_id, status="ready", scenario=s.Scenario.model_validate(info.result)
            )
        if isinstance(info.result, JobError):
            error = info.result.message
        elif info.success:
            error = "The scenario changed or is no longer available."
        else:
            error = "The scenario could not be regenerated. Try again."
        return s.ScenarioRegeneration(job_id=job_id, status="failed", generation_error=error)
    return s.ScenarioRegeneration(job_id=job_id, status="queued")
