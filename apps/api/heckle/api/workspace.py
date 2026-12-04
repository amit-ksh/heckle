"""Workspace details and Clerk membership synchronization."""

import base64
import binascii
import hashlib
import hmac
import json
from datetime import UTC, date, datetime
from time import time
from typing import Annotated, Literal, cast

from fastapi import APIRouter, Depends, Header, Request
from pydantic import BaseModel, Field, PositiveInt, StringConstraints
from sqlalchemy import func, select

from heckle.api import schemas as s
from heckle.api.auth import (
    Context,
    WorkspaceReadContext,
    clerk_role,
    observe_billing,
    permit,
    plan_features,
    provision_workspace,
    sync_member,
)
from heckle.api.common import lock_workspace
from heckle.api.dependencies import Session
from heckle.api.errors import ApiError, errors, missing
from heckle.api.permissions import Role
from heckle.core.config import Settings
from heckle.domain.credits import Plan, calendar_month, current_grant, grant_credits, usage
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
    redact_report_cards: bool
    retention_days: int


class WorkspaceUpdate(s.Input):
    redact_report_cards: bool | None = None
    retention_days: PositiveInt | None = None


class MemberView(s.Output):
    id: s.Id
    clerk_user_id: str
    name: str | None
    email: str | None
    role: Role


class DailySpend(s.Output):
    date: date
    spend_cents: int


class WorkspaceUsage(s.Output):
    plan: Plan
    credits_granted: int
    credits_used: int
    credits_remaining: int
    reset_at: datetime
    spend_per_day: list[DailySpend]


def member_role(role: str) -> Role:
    if role in ("tester", "member"):
        return "tester"
    if role == "owner":
        return "admin"
    return clerk_role(role)


@router.get("/workspace", operation_id="getWorkspace", responses=errors(401, 403, 503))
async def get_workspace(
    session: Session, ctx: WorkspaceReadContext, request: Request
) -> WorkspaceView:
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
        plan=ctx.plan,
        role=ctx.role,
        member_count=count or 0,
        telephony_mode=settings.telephony_mode,
        redact_report_cards=workspace.redact_report_cards,
        retention_days=settings.retention_days(ctx.plan, workspace.retention_days_override),
    )


@router.patch(
    "/workspace",
    operation_id="updateWorkspace",
    dependencies=[Depends(permit("admin"))],
    responses=errors(401, 403, 422, 503),
)
async def update_workspace(
    body: WorkspaceUpdate, session: Session, ctx: Context, request: Request
) -> WorkspaceView:
    workspace = await lock_workspace(session, ctx)
    settings: Settings = request.app.state.settings
    if "retention_days" in body.model_fields_set:
        maximum = settings.retention_days(ctx.plan)
        if body.retention_days is not None and body.retention_days > maximum:
            raise ApiError(
                422, "validation_error", "Retention exceeds the plan limit", maximum=maximum
            )
        workspace.retention_days_override = body.retention_days
    if body.redact_report_cards is not None:
        workspace.redact_report_cards = body.redact_report_cards
    return await get_workspace(session, ctx, request)


@router.get("/workspace/usage", operation_id="getWorkspaceUsage", responses=errors(401, 403, 503))
async def get_workspace_usage(session: Session, ctx: Context) -> WorkspaceUsage:
    await lock_workspace(session, ctx)
    grant = await current_grant(session, ctx.workspace_id, ctx.plan)
    used, spend = await usage(session, grant)
    return WorkspaceUsage(
        plan=ctx.plan,
        credits_granted=grant.amount,
        credits_used=used,
        credits_remaining=max(0, grant.amount - used),
        reset_at=grant.reset_at,
        spend_per_day=[DailySpend(date=day, spend_cents=cents) for day, cents in spend],
    )


@router.get(
    "/workspace/members",
    operation_id="listMembers",
    responses=errors(401, 403, 503),
    dependencies=[Depends(permit("read", "roles"))],
)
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


class BillingPayer(BaseModel):
    organization_id: Annotated[str, StringConstraints(pattern=r"^org_[A-Za-z0-9]+$")] | None = None
    organization_name: s.Text | None = None
    user_id: Annotated[str, StringConstraints(pattern=r"^user_[A-Za-z0-9]+$")] | None = None


class BillingPlan(BaseModel):
    slug: str


class BillingItem(BaseModel):
    status: str
    plan: BillingPlan | None = None
    period_start: PositiveInt | None = None
    period_end: PositiveInt | None = None
    plan_period: str = "month"


class SubscriptionData(BaseModel):
    payer: BillingPayer | None = None
    items: list[BillingItem] = Field(default_factory=list)


class SubscriptionItemData(BillingItem):
    payer: BillingPayer | None = None


async def sync_subscription(
    session: Session, payload: dict[str, object], *, single_item: bool
) -> None:
    event_at = payload["timestamp"]
    if type(event_at) is not int or event_at <= 0:
        raise ValueError("Invalid event timestamp")
    items: list[BillingItem]
    if single_item:
        subscription_item = SubscriptionItemData.model_validate(payload["data"])
        payer, items = subscription_item.payer, [subscription_item]
    else:
        subscription = SubscriptionData.model_validate(payload["data"])
        payer, items = subscription.payer, subscription.items
    if payer is None or not (payer.organization_id or payer.user_id):
        return
    scope = payer.organization_id or f"personal:{payer.user_id}"
    for item in items:
        slug = item.plan.slug if item.plan else None
        if item.status not in ("active", "canceled") or slug not in ("free", "pro", "team"):
            continue
        if slug == "free" or item.plan_period == "annual":
            start, end = calendar_month(datetime.fromtimestamp(event_at / 1000, UTC))
        elif item.period_start and item.period_end and item.period_end > item.period_start:
            start = datetime.fromtimestamp(item.period_start / 1000, UTC)
            end = datetime.fromtimestamp(item.period_end / 1000, UTC)
        else:
            continue
        workspace_id = await provision_workspace(
            session,
            scope,
            payer.organization_name
            or ("Organisation workspace" if payer.organization_id else "Personal workspace"),
        )
        await session.execute(
            select(Workspace.id).where(Workspace.id == workspace_id).with_for_update()
        )
        plan = cast(Plan, slug)
        await grant_credits(session, workspace_id, plan, start, end, event_at=event_at)
        await observe_billing(
            session,
            workspace_id,
            plan,
            plan_features(plan),
            event_at,
            end if slug != "free" and item.status == "canceled" else None,
            source="webhook",
        )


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
        if event_type in (
            "subscription.created",
            "subscription.updated",
            "subscription.active",
            "subscriptionItem.active",
            "subscriptionItem.updated",
        ):
            try:
                await sync_subscription(
                    session, payload, single_item=event_type.startswith("subscriptionItem.")
                )
            except (ValueError, KeyError, OverflowError, OSError) as exc:
                raise ApiError(422, "validation_error", "Invalid Clerk subscription event") from exc
            return s.WebhookAck()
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
