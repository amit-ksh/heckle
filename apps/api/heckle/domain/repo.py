"""Workspace-scoped data access and append-only evidence enforcement."""

import builtins
from typing import Any

from sqlalchemy import ColumnElement, Select, event, func, inspect, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from heckle.domain.models import (
    Agent,
    AuditLog,
    Call,
    CallEvent,
    Claim,
    Run,
    Verdict,
    Workspace,
    WorkspaceRecord,
)

_APPEND_ONLY = (CallEvent, Claim, Verdict, AuditLog)


class AppendOnlyError(ValueError):
    """Raised when a persisted evidence record would be changed."""


@event.listens_for(Session, "before_flush")
def _protect_evidence(session: Session, *_: object) -> None:
    # Rows returned by a repository are also tracked for implicit ORM writes.
    for row in session.deleted:
        if isinstance(row, _APPEND_ONLY):
            raise AppendOnlyError(f"{type(row).__name__} is append-only")
    for row in session.dirty:
        if isinstance(row, _APPEND_ONLY) and session.is_modified(row, include_collections=False):
            raise AppendOnlyError(f"{type(row).__name__} is append-only")


class WorkspaceScopedRepository[T: WorkspaceRecord]:
    def __init__(self, session: AsyncSession, workspace_id: str, model: type[T]) -> None:
        if not workspace_id:
            raise ValueError("workspace_id is required")
        self._session = session
        self._workspace_id = workspace_id
        self._model = model

    def _select(self) -> Select[T]:
        return select(self._model).where(self._model.workspace_id == self._workspace_id)

    async def get(self, entity_id: str, *, lock: bool = False) -> T | None:
        statement = self._select().where(self._model.id == entity_id)
        if lock:
            statement = statement.with_for_update().execution_options(populate_existing=True)
        result = await self._session.execute(statement)
        return result.scalar_one_or_none()

    async def list(self, *criteria: ColumnElement[bool]) -> list[T]:
        rows = await self._session.scalars(
            self._select().where(*criteria).order_by(self._model.created_at, self._model.id)
        )
        return list(rows)

    async def page(
        self, cursor: str | None, limit: int, *criteria: ColumnElement[bool]
    ) -> builtins.list[T]:
        statement = self._select().where(*criteria)
        if cursor is not None:
            statement = statement.where(self._model.id > cursor)
        rows = await self._session.scalars(statement.order_by(self._model.id).limit(limit))
        return list(rows)

    async def add(self, **values: Any) -> T:
        row = self._model(workspace_id=self._workspace_id, **values)
        self._session.add(row)
        await self._session.flush()
        return row

    async def update(self, entity_id: str, **changes: Any) -> T | None:
        if issubclass(self._model, _APPEND_ONLY):
            raise AppendOnlyError(f"{self._model.__name__} is append-only")
        writable = set(inspect(self._model).column_attrs.keys()) - {
            "id",
            "workspace_id",
            "created_at",
            "updated_at",
        }
        if invalid := changes.keys() - writable:
            raise ValueError(f"Cannot update fields: {', '.join(sorted(invalid))}")

        if not changes:
            return await self.get(entity_id)

        statement = (
            update(self._model)
            .where(self._model.workspace_id == self._workspace_id, self._model.id == entity_id)
            .values(**changes)
            .returning(self._model)
            .execution_options(populate_existing=True)
        )
        result = await self._session.execute(statement)
        return result.scalar_one_or_none()


class AgentRepository(WorkspaceScopedRepository[Agent]):
    def __init__(self, session: AsyncSession, workspace_id: str) -> None:
        super().__init__(session, workspace_id, Agent)

    def _select(self) -> Select[Agent]:
        return super()._select().where(Agent.deleted_at.is_(None))


class RunRepository(WorkspaceScopedRepository[Run]):
    def __init__(self, session: AsyncSession, workspace_id: str) -> None:
        super().__init__(session, workspace_id, Run)

    async def add(self, **values: Any) -> Run:
        await self._session.execute(
            select(Workspace.id).where(Workspace.id == self._workspace_id).with_for_update()
        )
        latest = await self._session.scalar(
            select(func.max(Run.number)).where(Run.workspace_id == self._workspace_id)
        )
        return await super().add(number=(latest or 0) + 1, **values)


class CallRepository(WorkspaceScopedRepository[Call]):
    def __init__(self, session: AsyncSession, workspace_id: str) -> None:
        super().__init__(session, workspace_id, Call)
