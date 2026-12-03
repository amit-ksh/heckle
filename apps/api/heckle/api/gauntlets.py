"""Heckler library and editable gauntlets."""

from fastapi import APIRouter, Response
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from heckle.api import fixtures
from heckle.api import schemas as s
from heckle.api.auth import Context
from heckle.api.common import Cursor, Limit, lock_workspace, paginate, require
from heckle.api.dependencies import Session
from heckle.api.errors import ApiError, errors, missing
from heckle.domain import models as m
from heckle.domain.repo import AgentRepository, WorkspaceScopedRepository
from heckle.domain.seed import seed_starter_hecklers

hecklers = APIRouter(tags=["hecklers"], responses=errors(401, 404, 422, 503))
gauntlets = APIRouter(tags=["gauntlets"], responses=errors(401, 404, 409, 422, 503))


async def get_heckler(session: AsyncSession, workspace_id: str, id: str) -> m.Heckler:
    custom = await WorkspaceScopedRepository(session, workspace_id, m.Heckler).get(id)
    if custom is not None:
        return custom
    library = WorkspaceScopedRepository(session, m.LIBRARY_WORKSPACE_ID, m.Heckler)
    row = await library.get(id)
    if row is None and id in {fixtures.fixture_id("hkl", index) for index in range(1, 8)}:
        await seed_starter_hecklers(session)
        row = await library.get(id)
    if row is None:
        raise missing("Heckler")
    return row


@hecklers.get("/hecklers", operation_id="listHecklers")
async def list_hecklers(
    session: Session,
    ctx: Context,
    cursor: Cursor = None,
    limit: Limit = 20,
) -> s.Page[s.Heckler]:
    library = WorkspaceScopedRepository(session, m.LIBRARY_WORKSPACE_ID, m.Heckler)
    if await library.get(fixtures.fixture_id("hkl", 1)) is None:
        await seed_starter_hecklers(session)
    rows, next_cursor = paginate(
        await library.page(cursor, limit + 1)
        + await WorkspaceScopedRepository(session, ctx.workspace_id, m.Heckler).page(
            cursor, limit + 1
        ),
        limit,
    )
    return s.Page[s.Heckler](
        items=[s.Heckler.model_validate(row) for row in rows], next_cursor=next_cursor
    )


@hecklers.post("/hecklers", operation_id="createHeckler", status_code=201)
async def create_heckler(body: s.HecklerCreate, session: Session, ctx: Context) -> s.Heckler:
    row = await WorkspaceScopedRepository(session, ctx.workspace_id, m.Heckler).add(
        **body.model_dump(mode="json")
    )
    return s.Heckler.model_validate(row)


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
    )


async def save_scenario(
    session: AsyncSession,
    workspace_id: str,
    body: s.ScenarioCreate,
    *,
    id: str | None = None,
    gauntlet_id: str | None = None,
) -> m.Scenario:
    repo = WorkspaceScopedRepository(session, workspace_id, m.Scenario)
    heckler = await get_heckler(session, workspace_id, body.heckler_id)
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


@gauntlets.post("/agents/{id}/gauntlets:generate", operation_id="generateGauntlet", status_code=201)
async def generate_gauntlet(
    id: s.Id,
    body: s.GauntletGenerate,
    session: Session,
    ctx: Context,
) -> s.Gauntlet:
    await lock_workspace(session, ctx)
    await require(AgentRepository(session, ctx.workspace_id), id)
    gauntlet = await WorkspaceScopedRepository(session, ctx.workspace_id, m.Gauntlet).add(
        agent_id=id,
        name=body.name,
    )
    for template in fixtures.SCENARIOS[: body.scenario_count]:
        await save_scenario(
            session,
            ctx.workspace_id,
            s.ScenarioCreate.model_validate(template.model_dump(exclude={"id", "gauntlet_id"})),
            gauntlet_id=gauntlet.id,
        )
    return await gauntlet_view(session, gauntlet)


@gauntlets.get("/gauntlets/{id}", operation_id="getGauntlet")
async def get_gauntlet(id: s.Id, session: Session, ctx: Context) -> s.Gauntlet:
    if id == fixtures.GAUNTLET_ID:
        return fixtures.GAUNTLET
    repo = WorkspaceScopedRepository(session, ctx.workspace_id, m.Gauntlet)
    return await gauntlet_view(session, await require(repo, id))


@gauntlets.patch("/gauntlets/{id}", operation_id="updateGauntlet")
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
        await save_scenario(session, ctx.workspace_id, body, gauntlet_id=gauntlet.id)
    )


@gauntlets.patch("/scenarios/{id}", operation_id="updateScenario")
async def update_scenario(
    id: s.Id,
    body: s.ScenarioUpdate,
    session: Session,
    ctx: Context,
) -> s.Scenario:
    await lock_workspace(session, ctx)
    scenario = await require(WorkspaceScopedRepository(session, ctx.workspace_id, m.Scenario), id)
    fields = scenario_view(scenario).model_dump(exclude={"id", "gauntlet_id"})
    fields.update(body.model_dump(exclude_none=True))
    return scenario_view(
        await save_scenario(
            session, ctx.workspace_id, s.ScenarioCreate.model_validate(fields), id=id
        )
    )


@gauntlets.delete("/scenarios/{id}", operation_id="deleteScenario", status_code=204)
async def delete_scenario(id: s.Id, session: Session, ctx: Context) -> Response:
    await lock_workspace(session, ctx)
    scenario = await require(WorkspaceScopedRepository(session, ctx.workspace_id, m.Scenario), id)
    try:
        async with session.begin_nested():
            await session.delete(scenario)
            await session.flush()
    except IntegrityError as exc:
        raise ApiError(409, "conflict", "This scenario is referenced by a run") from exc
    return Response(status_code=204)
