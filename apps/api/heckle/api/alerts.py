"""Manage workspace Slack and signed webhook alert channels."""

import secrets
from datetime import datetime
from typing import Annotated, Literal

import httpx
from fastapi import APIRouter, Depends, Request, Response
from pydantic import Field, StringConstraints, model_validator

from heckle.api import schemas as s
from heckle.api.auth import Context, permit
from heckle.api.dependencies import Session
from heckle.api.errors import ApiError, errors, missing
from heckle.core.config import Settings
from heckle.core.ids import new_id
from heckle.core.outbound import UnsafeTarget, resolve_target
from heckle.domain import models as m
from heckle.domain.repo import WorkspaceScopedRepository
from heckle.workers.alerts import AlertEvent, queue_delivery

router = APIRouter(
    prefix="/workspace/alert-channels",
    tags=["workspace"],
    dependencies=[Depends(permit("admin", "alerts"))],
    responses=errors(401, 403, 404, 409, 422, 503),
)
type AlertKind = Literal["slack", "webhook"]
Target = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4096)]
Events = Annotated[list[AlertEvent], Field(min_length=1, max_length=4)]


class AlertChannelCreate(s.Input):
    kind: AlertKind
    name: s.Text
    target_url: Target
    events: Events
    enabled: bool = True


class AlertChannelUpdate(s.Input):
    kind: AlertKind | None = None
    name: s.Text | None = None
    target_url: Target | None = None
    events: Events | None = None
    enabled: bool | None = None

    @model_validator(mode="after")
    def reject_nulls(self) -> "AlertChannelUpdate":
        if any(getattr(self, field) is None for field in self.model_fields_set):
            raise ValueError("Alert channel fields cannot be null")
        return self


class AlertChannelView(s.Output):
    id: s.Id
    kind: AlertKind
    name: str
    target_url: str
    events: list[AlertEvent]
    enabled: bool
    created_at: datetime
    updated_at: datetime


class AlertChannelSaved(AlertChannelView):
    signing_secret: str | None


class AlertChannelTest(s.Output):
    delivery_id: s.Id


async def validate_target(target: str, settings: Settings) -> str:
    try:
        url, _ = await resolve_target(target, settings)
    except UnsafeTarget as exc:
        raise ApiError(422, "invalid_alert_target", str(exc)) from exc
    return str(url)


def channel_view(row: m.AlertChannel) -> AlertChannelView:
    url = httpx.URL(row.target_url)
    return AlertChannelView.model_validate(
        {
            "id": row.id,
            "kind": row.kind,
            "name": row.name,
            "target_url": f"{url.scheme}://{url.netloc.decode('ascii')}/***",
            "events": row.events,
            "enabled": row.enabled,
            "created_at": row.created_at,
            "updated_at": row.updated_at,
        }
    )


def audit(session: Session, ctx: Context, row: m.AlertChannel, action: str) -> None:
    session.add(
        m.AuditLog(workspace_id=ctx.workspace_id, actor=ctx.member_id, action=action, target=row.id)
    )


@router.get("", operation_id="listAlertChannels")
async def list_alert_channels(session: Session, ctx: Context) -> list[AlertChannelView]:
    return [
        channel_view(row)
        for row in await WorkspaceScopedRepository(session, ctx.workspace_id, m.AlertChannel).list()
    ]


@router.post("", operation_id="createAlertChannel", status_code=201)
async def create_alert_channel(
    body: AlertChannelCreate,
    request: Request,
    response: Response,
    session: Session,
    ctx: Context,
) -> AlertChannelSaved:
    fields = body.model_dump()
    fields["target_url"] = await validate_target(body.target_url, request.app.state.settings)
    fields["events"] = list(dict.fromkeys(body.events))
    secret = secrets.token_urlsafe(32) if body.kind == "webhook" else None
    row = await WorkspaceScopedRepository(session, ctx.workspace_id, m.AlertChannel).add(
        **fields, signing_secret=secret
    )
    audit(session, ctx, row, "alert_channel.created")
    response.headers["Cache-Control"] = "no-store"
    return AlertChannelSaved(**channel_view(row).model_dump(), signing_secret=secret)


@router.patch("/{id}", operation_id="updateAlertChannel")
async def update_alert_channel(
    id: s.Id,
    body: AlertChannelUpdate,
    request: Request,
    response: Response,
    session: Session,
    ctx: Context,
) -> AlertChannelSaved:
    fields = body.model_dump(exclude_unset=True)
    if body.target_url is not None:
        fields["target_url"] = await validate_target(body.target_url, request.app.state.settings)
    if body.events is not None:
        fields["events"] = list(dict.fromkeys(body.events))
    repo = WorkspaceScopedRepository(session, ctx.workspace_id, m.AlertChannel)
    row = await repo.get(id, lock=True)
    if row is None:
        raise missing("Alert channel")
    secret = None
    if body.kind is not None and body.kind != row.kind:
        secret = secrets.token_urlsafe(32) if body.kind == "webhook" else None
        fields["signing_secret"] = secret
    if fields:
        saved = await repo.update(id, **fields)
        assert saved is not None
        row = saved
        audit(session, ctx, row, "alert_channel.updated")
    response.headers["Cache-Control"] = "no-store"
    return AlertChannelSaved(**channel_view(row).model_dump(), signing_secret=secret)


@router.delete("/{id}", operation_id="deleteAlertChannel", status_code=204)
async def delete_alert_channel(id: s.Id, session: Session, ctx: Context) -> None:
    row = await WorkspaceScopedRepository(session, ctx.workspace_id, m.AlertChannel).get(
        id, lock=True
    )
    if row is None:
        raise missing("Alert channel")
    audit(session, ctx, row, "alert_channel.deleted")
    await session.delete(row)


@router.post("/{id}/test", operation_id="testAlertChannel", status_code=202)
async def test_alert_channel(
    id: s.Id,
    request: Request,
    session: Session,
    ctx: Context,
) -> AlertChannelTest:
    row = await WorkspaceScopedRepository(session, ctx.workspace_id, m.AlertChannel).get(id)
    if row is None:
        raise missing("Alert channel")
    if not row.enabled:
        raise ApiError(409, "alert_channel_disabled", "Enable this alert channel before testing it")
    settings: Settings = request.app.state.settings
    delivery = await queue_delivery(
        session,
        request.app.state.redis,
        settings,
        row,
        "test",
        new_id("test"),
        {"title": "Heckle test alert", "details_url": settings.public_web_url},
    )
    if delivery.status == "queue_failed":
        raise ApiError(503, "service_unavailable", "The alert queue is unavailable")
    return AlertChannelTest(delivery_id=delivery.id)
