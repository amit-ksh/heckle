"""Workspace-scoped data access and append-only evidence enforcement."""

from typing import Any

from sqlalchemy import Select, event, inspect, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from heckle.domain.models import Agent, Call, CallEvent, Claim, Run, Verdict, WorkspaceRecord

_APPEND_ONLY = (CallEvent, Claim, Verdict)


class AppendOnlyError(ValueError):
    """Raised when a persisted evidence record would be changed."""


@event.listens_for(Session, "before_flush")
def _protect_evidence(session: Session, *_: object) -> None:
    # Rows returned by a repository are also tracked for implicit ORM writes.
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

    async def get(self, entity_id: str) -> T | None:
        result = await self._session.execute(self._select().where(self._model.id == entity_id))
        return result.scalar_one_or_none()

    async def list(self) -> list[T]:
        rows = await self._session.scalars(
            self._select().order_by(self._model.created_at, self._model.id)
        )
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


class RunRepository(WorkspaceScopedRepository[Run]):
    def __init__(self, session: AsyncSession, workspace_id: str) -> None:
        super().__init__(session, workspace_id, Run)


class CallRepository(WorkspaceScopedRepository[Call]):
    def __init__(self, session: AsyncSession, workspace_id: str) -> None:
        super().__init__(session, workspace_id, Call)
