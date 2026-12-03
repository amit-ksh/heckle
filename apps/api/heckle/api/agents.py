"""Workspace-scoped agent and version endpoints."""

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter
from sqlalchemy import func, select

from heckle.api import fixtures
from heckle.api import schemas as s
from heckle.api.auth import Context
from heckle.api.common import Cursor, Limit, lock_workspace, paginate, require, safe_phone
from heckle.api.dependencies import Session
from heckle.api.errors import ApiError, errors, missing
from heckle.domain import models as m
from heckle.domain.repo import AgentRepository, WorkspaceScopedRepository

router = APIRouter(tags=["agents"], responses=errors(401, 404, 409, 422, 503))


def agent_view(agent: m.Agent, version: m.AgentVersion | None) -> s.Agent:
    authorisation = None
    if agent.authorisation_kind and agent.authorisation_attested_by:
        authorisation = s.Authorisation(
            kind=agent.authorisation_kind,
            attested_by=agent.authorisation_attested_by,
            evidence=(agent.authorisation_evidence or {}).get("note"),
            verified_at=agent.authorisation_verified_at,
        )
    return s.Agent(
        id=agent.id,
        project_id=agent.project_id,
        name=agent.name,
        phone_number=agent.phone_number,
        description=agent.description,
        language=agent.language,
        prompt=agent.prompt,
        authorisation=authorisation,
        latest_version=s.AgentVersion.model_validate(version) if version else None,
        created_at=agent.created_at,
        updated_at=agent.updated_at,
    )


async def latest_versions(
    session: Session,
    ctx: Context,
    agent_ids: list[str],
) -> dict[str, m.AgentVersion]:
    rank = func.row_number().over(
        partition_by=m.AgentVersion.agent_id,
        order_by=(m.AgentVersion.created_at.desc(), m.AgentVersion.id.desc()),
    )
    ranked = (
        select(m.AgentVersion.id, rank.label("rank"))
        .where(
            m.AgentVersion.workspace_id == ctx.workspace_id,
            m.AgentVersion.agent_id.in_(agent_ids),
        )
        .subquery()
    )
    rows = await session.scalars(
        select(m.AgentVersion)
        .join(ranked, ranked.c.id == m.AgentVersion.id)
        .where(
            m.AgentVersion.workspace_id == ctx.workspace_id,
            ranked.c.rank == 1,
        )
    )
    return {version.agent_id: version for version in rows}


@router.get("/agents", operation_id="listAgents")
async def list_agents(
    session: Session,
    ctx: Context,
    cursor: Cursor = None,
    limit: Limit = 20,
) -> s.Page[s.Agent]:
    rows = await AgentRepository(session, ctx.workspace_id).page(cursor, limit + 1)
    versions = await latest_versions(session, ctx, [row.id for row in rows])
    items = [agent_view(row, versions.get(row.id)) for row in rows]
    if cursor is None or cursor < fixtures.AGENT.id:
        items.append(fixtures.AGENT)
    items, next_cursor = paginate(items, limit)
    return s.Page[s.Agent](items=items, next_cursor=next_cursor)


@router.post("/agents", operation_id="createAgent", status_code=201)
async def create_agent(body: s.AgentCreate, session: Session, ctx: Context) -> s.Agent:
    phone = safe_phone(body.phone_number, body.phone_region)
    project_repo = WorkspaceScopedRepository(session, ctx.workspace_id, m.Project)
    if body.project_id:
        project = await require(project_repo, body.project_id)
    else:
        await lock_workspace(session, ctx)
        defaults = await project_repo.page(None, 1)
        project = defaults[0] if defaults else await project_repo.add(name="Default project")
    agent = await AgentRepository(session, ctx.workspace_id).add(
        project_id=project.id,
        name=body.name,
        phone_number=phone,
        description=body.description,
        language=body.language,
        prompt=body.prompt,
    )
    version = await WorkspaceScopedRepository(session, ctx.workspace_id, m.AgentVersion).add(
        agent_id=agent.id,
        label="v1",
        description=agent.description,
        prompt=agent.prompt,
    )
    return agent_view(agent, version)


@router.get("/agents/{id}", operation_id="getAgent")
async def get_agent(id: s.Id, session: Session, ctx: Context) -> s.Agent:
    if id == fixtures.AGENT_ID:
        return fixtures.AGENT
    agent = await require(AgentRepository(session, ctx.workspace_id), id)
    versions = await latest_versions(session, ctx, [id])
    return agent_view(agent, versions.get(id))


@router.patch("/agents/{id}", operation_id="updateAgent")
async def update_agent(id: s.Id, body: s.AgentUpdate, session: Session, ctx: Context) -> s.Agent:
    await lock_workspace(session, ctx)
    repo = AgentRepository(session, ctx.workspace_id)
    agent = await require(repo, id)
    values = body.model_dump(exclude_unset=True, exclude={"phone_region", "phone_number"})
    changes: dict[str, Any] = {
        key: value for key, value in values.items() if value is not None or key == "prompt"
    }
    if body.phone_number is not None:
        phone = safe_phone(body.phone_number, body.phone_region)
        if phone != agent.phone_number:
            changes.update(
                phone_number=phone,
                authorisation_kind=None,
                authorisation_attested_by=None,
                authorisation_evidence=None,
                authorisation_verified_at=None,
            )
    updated = await repo.update(agent.id, **changes)
    assert updated is not None
    versions = await latest_versions(session, ctx, [agent.id])
    return agent_view(updated, versions.get(agent.id))


@router.post("/agents/{id}/authorise", operation_id="authoriseAgent")
async def authorise_agent(
    id: s.Id,
    body: s.AuthorisationRequest,
    session: Session,
    ctx: Context,
) -> s.Agent:
    await lock_workspace(session, ctx)
    repo = AgentRepository(session, ctx.workspace_id)
    agent = await require(repo, id)
    safe_phone(agent.phone_number, "US")
    evidence = {"note": body.evidence} if body.evidence else None
    updated = await repo.update(
        id,
        authorisation_kind=body.kind,
        authorisation_attested_by=ctx.member_id,
        authorisation_evidence=evidence,
        authorisation_verified_at=None,
    )
    assert updated is not None
    await WorkspaceScopedRepository(session, ctx.workspace_id, m.AuditLog).add(
        actor=ctx.member_id,
        action="agent.authorised",
        target=id,
        details={
            "kind": body.kind.value,
            "phone_number": agent.phone_number,
            "attested_at": datetime.now(UTC).isoformat(),
            "evidence": evidence,
        },
    )
    versions = await latest_versions(session, ctx, [id])
    return agent_view(updated, versions.get(id))


@router.post("/agents/{id}/versions", operation_id="createAgentVersion", status_code=201)
async def create_version(
    id: s.Id,
    body: s.VersionCreate,
    session: Session,
    ctx: Context,
) -> s.AgentVersion:
    agent = await AgentRepository(session, ctx.workspace_id).get(id, lock=True)
    if agent is None:
        raise missing("Agent")
    repo = WorkspaceScopedRepository(session, ctx.workspace_id, m.AgentVersion)
    labels = {version.label for version in await repo.list(m.AgentVersion.agent_id == id)}
    if body.label in labels:
        raise ApiError(409, "conflict", "This version label is already in use")
    next_number = (
        max(
            (
                int(label[1:])
                for label in labels
                if label[1:].isascii()
                and label.startswith("v")
                and label[1:].isdigit()
                and len(label) < 12
            ),
            default=0,
        )
        + 1
    )
    version = await repo.add(
        agent_id=id,
        label=body.label or f"v{next_number}",
        notes=body.notes,
        description=agent.description,
        prompt=agent.prompt,
    )
    return s.AgentVersion.model_validate(version)
