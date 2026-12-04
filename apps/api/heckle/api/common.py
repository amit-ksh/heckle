"""Shared workspace and pagination operations for API routes."""

from typing import Annotated, Protocol

from fastapi import Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from heckle.api.auth import RequestContext
from heckle.api.errors import ApiError, missing
from heckle.api.permissions import UPGRADE_URL
from heckle.api.schemas import Id
from heckle.domain.models import Agent, AuthorisationKind, Workspace, WorkspaceRecord
from heckle.domain.repo import WorkspaceScopedRepository
from heckle.telephony.numbers import NumberError, normalise_number

Cursor = Annotated[Id | None, Query(description="Pass next_cursor from the preceding page.")]
Limit = Annotated[int, Query(ge=1, le=100)]


class HasId(Protocol):
    @property
    def id(self) -> str: ...


def paginate[T: HasId](items: list[T], limit: int) -> tuple[list[T], str | None]:
    ordered = sorted(items, key=lambda item: item.id)
    return ordered[:limit], ordered[limit - 1].id if len(ordered) > limit else None


async def require[T: WorkspaceRecord](repo: WorkspaceScopedRepository[T], id: str) -> T:
    row = await repo.get(id)
    if row is None:
        raise missing("Resource")
    return row


async def lock_workspace(session: AsyncSession, ctx: RequestContext) -> Workspace:
    workspace = await session.scalar(
        select(Workspace).where(Workspace.id == ctx.workspace_id).with_for_update()
    )
    if workspace is None:
        raise missing("Workspace")
    return workspace


async def require_free_agent_slot(session: AsyncSession, agent: Agent) -> None:
    first = await session.scalar(
        select(Agent.id)
        .where(
            Agent.workspace_id == agent.workspace_id,
            Agent.deleted_at.is_(None),
            Agent.authorisation_kind.in_((AuthorisationKind.OWNED, AuthorisationKind.PERMISSION)),
            Agent.authorisation_attested_by.is_not(None),
        )
        .order_by(Agent.created_at, Agent.id)
        .limit(1)
    )
    if first is not None and first != agent.id:
        raise ApiError(
            403,
            "real_agent_limit",
            "The Free plan allows one authorized real agent",
            limit=1,
            upgrade_url=UPGRADE_URL,
        )


def safe_phone(number: str, region: str) -> str:
    try:
        return normalise_number(number, region)
    except NumberError as exc:
        raise ApiError(422, exc.code, str(exc)) from exc
