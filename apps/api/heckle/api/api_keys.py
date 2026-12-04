"""Manage workspace credentials used by the CI API."""

import secrets
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Request, Response

from heckle.api import schemas as s
from heckle.api.auth import API_KEY_PREFIX, Context, api_key_hash, permit
from heckle.api.dependencies import Session
from heckle.api.errors import errors, missing
from heckle.domain import models as m
from heckle.domain.repo import WorkspaceScopedRepository

router = APIRouter(
    prefix="/workspace/api-keys",
    tags=["workspace"],
    dependencies=[Depends(permit("admin", "ci_gate"))],
    responses=errors(401, 403, 404, 422, 503),
)


class ApiKeyCreate(s.Input):
    name: s.Text


class ApiKeyView(s.Output):
    id: s.Id
    name: str
    prefix: str
    created_by: s.Id
    created_at: datetime
    last_used_at: datetime | None
    revoked_at: datetime | None


class ApiKeyCreated(ApiKeyView):
    key: str


@router.post("", operation_id="createApiKey", status_code=201)
async def create_api_key(
    body: ApiKeyCreate, request: Request, response: Response, session: Session, ctx: Context
) -> ApiKeyCreated:
    secret = API_KEY_PREFIX + secrets.token_urlsafe(24)
    row = await WorkspaceScopedRepository(session, ctx.workspace_id, m.ApiKey).add(
        name=body.name,
        prefix=secret[:8],
        secret_hash=api_key_hash(request.app.state.settings, secret),
        created_by=ctx.member_id,
    )
    session.add(
        m.AuditLog(
            workspace_id=ctx.workspace_id,
            actor=ctx.member_id,
            action="api_key.created",
            target=row.id,
        )
    )
    response.headers["Cache-Control"] = "no-store"
    return ApiKeyCreated(**ApiKeyView.model_validate(row).model_dump(), key=secret)


@router.get("", operation_id="listApiKeys")
async def list_api_keys(session: Session, ctx: Context) -> list[ApiKeyView]:
    return [
        ApiKeyView.model_validate(row)
        for row in await WorkspaceScopedRepository(session, ctx.workspace_id, m.ApiKey).list()
    ]


@router.delete("/{id}", operation_id="revokeApiKey", status_code=204)
async def revoke_api_key(id: s.Id, session: Session, ctx: Context) -> None:
    row = await WorkspaceScopedRepository(session, ctx.workspace_id, m.ApiKey).get(id, lock=True)
    if row is None:
        raise missing("API key")
    if row.revoked_at is None:
        row.revoked_at = datetime.now(UTC)
        session.add(
            m.AuditLog(
                workspace_id=ctx.workspace_id,
                actor=ctx.member_id,
                action="api_key.revoked",
                target=row.id,
            )
        )
