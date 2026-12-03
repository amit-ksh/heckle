"""Shared workspace and pagination operations for API routes."""

from typing import Annotated, Protocol

from fastapi import Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from heckle.api.auth import RequestContext
from heckle.api.errors import ApiError, missing
from heckle.api.schemas import Id
from heckle.domain.models import Workspace, WorkspaceRecord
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


def safe_phone(number: str, region: str) -> str:
    try:
        return normalise_number(number, region)
    except NumberError as exc:
        raise ApiError(422, exc.code, str(exc)) from exc
