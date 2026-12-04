"""Workspace details and Clerk membership synchronization."""

import base64
import binascii
import hashlib
import hmac
import json
from time import time
from typing import Annotated, Literal

from fastapi import APIRouter, Header, Request
from pydantic import BaseModel, PositiveInt, StringConstraints
from sqlalchemy import func, select

from heckle.api import schemas as s
from heckle.api.auth import Context, clerk_role, provision_workspace, sync_member
from heckle.api.dependencies import Session
from heckle.api.errors import ApiError, errors, missing
from heckle.api.permissions import Role
from heckle.core.config import Settings
from heckle.domain.models import Member, Workspace
from heckle.domain.repo import WorkspaceScopedRepository

router = APIRouter(tags=["workspace"])
webhooks = APIRouter(tags=["webhooks"])


class WorkspaceView(s.Output):
    name: str
    plan: str
    role: Role
    member_count: int
    telephony_mode: Literal["simulated", "twilio"]


class MemberView(s.Output):
    id: s.Id
    clerk_user_id: str
    name: str | None
    email: str | None
    role: Role


def member_role(role: str) -> Role:
    if role in ("tester", "member"):
        return "tester"
    if role == "owner":
        return "admin"
    return clerk_role(role)


@router.get("/workspace", operation_id="getWorkspace", responses=errors(401, 403, 503))
async def get_workspace(session: Session, ctx: Context, request: Request) -> WorkspaceView:
    workspace = await session.get(Workspace, ctx.workspace_id)
    if workspace is None:
        raise missing("Workspace")
    count = await session.scalar(
        select(func.count())
        .select_from(Member)
        .where(Member.workspace_id == ctx.workspace_id, Member.removed.is_(False))
    )
    settings: Settings = request.app.state.settings
    return WorkspaceView(
        name=workspace.name,
        plan=workspace.plan,
        role=ctx.role,
        member_count=count or 0,
        telephony_mode=settings.telephony_mode,
    )


@router.get("/workspace/members", operation_id="listMembers", responses=errors(401, 403, 503))
async def list_members(session: Session, ctx: Context) -> list[MemberView]:
    rows = await WorkspaceScopedRepository(session, ctx.workspace_id, Member).list(
        Member.removed.is_(False)
    )
    return [
        MemberView(
            id=row.id,
            clerk_user_id=row.clerk_user_id,
            name=row.name,
            email=row.email,
            role=member_role(row.role),
        )
        for row in rows
    ]


class Organisation(BaseModel):
    id: Annotated[str, StringConstraints(pattern=r"^org_[A-Za-z0-9]+$")]
    name: s.Text | None = None


class PublicUserData(BaseModel):
    user_id: Annotated[str, StringConstraints(pattern=r"^user_[A-Za-z0-9]+$")]
    first_name: str | None = None
    last_name: str | None = None
    identifier: str | None = None


class MembershipData(BaseModel):
    organization: Organisation
    public_user_data: PublicUserData
    role: str = ""


class MembershipEvent(BaseModel):
    timestamp: PositiveInt
    data: MembershipData


def valid_signature(secret: str, body: bytes, id: str, timestamp: str, signature: str) -> bool:
    try:
        if not id or abs(time() - int(timestamp)) > 300 or not secret.startswith("whsec_"):
            return False
        key = base64.b64decode(secret.removeprefix("whsec_"), validate=True)
        if not key:
            return False
        signed = f"{id}.{timestamp}.".encode() + body
        expected = hmac.digest(key, signed, hashlib.sha256)
        for entry in signature.split():
            version, _, encoded = entry.partition(",")
            if version == "v1":
                try:
                    candidate = base64.b64decode(encoded, validate=True)
                except binascii.Error:
                    continue
                if hmac.compare_digest(expected, candidate):
                    return True
    except (ValueError, OverflowError):
        return False
    return False


@webhooks.post(
    "/webhooks/clerk", operation_id="receiveClerkWebhook", responses=errors(401, 422, 503)
)
async def receive_clerk_webhook(
    request: Request,
    session: Session,
    svix_id: Annotated[str, Header()] = "",
    svix_timestamp: Annotated[str, Header()] = "",
    svix_signature: Annotated[str, Header()] = "",
) -> s.WebhookAck:
    settings: Settings = request.app.state.settings
    secret = settings.clerk_webhook_secret.get_secret_value()
    if not secret:
        raise ApiError(503, "service_unavailable", "Clerk webhooks are not configured")
    body = await request.body()
    if not valid_signature(secret, body, svix_id, svix_timestamp, svix_signature):
        raise ApiError(401, "invalid_signature", "Invalid Clerk webhook signature")
    try:
        payload = json.loads(body)
        if not isinstance(payload, dict):
            raise ValueError("Expected an event object")
        event_type = payload.get("type")
        if event_type not in (
            "organizationMembership.created",
            "organizationMembership.updated",
            "organizationMembership.deleted",
        ):
            return s.WebhookAck()
        event = MembershipEvent.model_validate(payload)
    except ValueError as exc:
        raise ApiError(422, "validation_error", "Invalid Clerk membership event") from exc
    org = event.data.organization
    user = event.data.public_user_data
    name = " ".join(part for part in (user.first_name, user.last_name) if part)
    email = user.identifier if user.identifier and "@" in user.identifier else None
    workspace_id = await provision_workspace(session, org.id, org.name or "Organisation workspace")
    await sync_member(
        session,
        workspace_id,
        user.user_id,
        clerk_role(event.data.role),
        event_at=event.timestamp,
        removed=event_type == "organizationMembership.deleted",
        name=name or None,
        email=email,
    )
    # A membership event may be the first source of the actual organisation name.
    workspace = await session.get(Workspace, workspace_id)
    if workspace is not None and org.name and workspace.name == "Organisation workspace":
        workspace.name = org.name
    return s.WebhookAck()
