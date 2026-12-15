"""Workspaces, their members and usage."""

from datetime import date, datetime
from typing import Literal, cast

from fastapi import APIRouter, Depends, Request, Response
from pydantic import PositiveInt
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from heckle.api import schemas as s
from heckle.api.auth import (
    Context,
    IdentityContext,
    RequestContext,
    WorkspaceReadContext,
    create_team_workspace,
    lock_workspace_row,
    permit,
    personal_workspace,
    workspace_entitlements,
)
from heckle.api.common import lock_workspace
from heckle.api.dependencies import Session
from heckle.api.errors import ApiError, errors, missing
from heckle.api.permissions import Role, require_permission
from heckle.core.config import Settings
from heckle.domain.credits import Plan, current_grant, usage
from heckle.domain.models import AuditLog, Member, Workspace
from heckle.domain.repo import WorkspaceScopedRepository

router = APIRouter(tags=["workspace"])


class WorkspaceView(s.Output):
    name: str
    plan: str
    role: Role
    member_count: int
    telephony_mode: Literal["simulated", "twilio"]
    redact_report_cards: bool
    retention_days: int


class WorkspaceUpdate(s.Input):
    name: s.WorkspaceName | None = None
    redact_report_cards: bool | None = None
    retention_days: PositiveInt | None = None


class MemberView(s.Output):
    id: s.Id
    user_id: str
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
    if body.name is not None:
        workspace.name = body.name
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
            user_id=row.user_id,
            name=row.name,
            email=row.email,
            role=cast(Role, row.role),
        )
        for row in rows
    ]


def summary(workspace: Workspace, role: Role, settings: Settings) -> s.WorkspaceSummary:
    plan, _ = workspace_entitlements(workspace, settings)
    return s.WorkspaceSummary(
        id=workspace.id, name=workspace.name, role=role, personal=workspace.personal, plan=plan
    )


def audit(
    session: AsyncSession, ctx: RequestContext, action: str, target: str, **details: object
) -> None:
    session.add(
        AuditLog(
            workspace_id=ctx.workspace_id,
            actor=ctx.member_id,
            action=action,
            target=target,
            details=details,
        )
    )


@router.get("/workspaces", operation_id="listWorkspaces", responses=errors(401, 503))
async def list_workspaces(
    session: Session, identity: IdentityContext, request: Request
) -> list[s.WorkspaceSummary]:
    settings: Settings = request.app.state.settings
    await personal_workspace(session, identity)
    rows = await session.execute(
        select(Workspace, Member.role)
        .join(Member, Member.workspace_id == Workspace.id)
        .where(Member.user_id == identity.user_id, Member.removed.is_(False))
        .order_by(Workspace.personal.desc(), Workspace.created_at, Workspace.id)
    )
    return [summary(workspace, cast(Role, role), settings) for workspace, role in rows.all()]


@router.post(
    "/workspaces", operation_id="createWorkspace", status_code=201, responses=errors(401, 422, 503)
)
async def create_workspace(
    body: s.WorkspaceCreate, session: Session, request: Request, identity: IdentityContext
) -> s.WorkspaceSummary:
    workspace = await create_team_workspace(session, body.name)
    member = Member(
        workspace_id=workspace.id,
        user_id=identity.user_id,
        role="admin",
        name=identity.name,
        email=identity.email,
    )
    session.add(member)
    await session.flush()
    session.add(
        AuditLog(
            workspace_id=workspace.id,
            actor=member.id,
            action="workspace.created",
            target=workspace.id,
            details={"name": workspace.name},
        )
    )
    return summary(workspace, "admin", request.app.state.settings)


async def active_admin_count(session: AsyncSession, workspace_id: str) -> int:
    return (
        await session.scalar(
            select(func.count())
            .select_from(Member)
            .where(
                Member.workspace_id == workspace_id,
                Member.removed.is_(False),
                Member.role == "admin",
            )
        )
        or 0
    )


async def require_admin_remains(
    session: AsyncSession, workspace_id: str, member: Member, new_role: Role | None
) -> None:
    """Reject a change that would leave the workspace without an active admin."""
    if member.removed or member.role != "admin" or new_role == "admin":
        return
    if await active_admin_count(session, workspace_id) <= 1:
        raise ApiError(409, "conflict", "A workspace needs at least one admin")


async def locked_member(session: AsyncSession, ctx: RequestContext, id: str) -> Member:
    await lock_workspace_row(session, ctx.workspace_id)
    row = await WorkspaceScopedRepository(session, ctx.workspace_id, Member).get(id, lock=True)
    if row is None or row.removed:
        raise missing("Member")
    return row


def member_view(row: Member) -> MemberView:
    return MemberView(
        id=row.id, user_id=row.user_id, name=row.name, email=row.email, role=cast(Role, row.role)
    )


@router.patch(
    "/workspace/members/{id}",
    operation_id="updateMember",
    dependencies=[Depends(permit("admin", "roles"))],
    responses=errors(401, 403, 404, 409, 422, 503),
)
async def update_member(
    id: s.Id, body: s.MemberUpdate, session: Session, ctx: Context
) -> MemberView:
    row = await locked_member(session, ctx, id)
    if row.role != body.role:
        await require_admin_remains(session, ctx.workspace_id, row, body.role)
        audit(
            session,
            ctx,
            "member.role_changed",
            row.id,
            previous_role=cast(Role, row.role),
            role=body.role,
        )
        row.role = body.role
    return member_view(row)


@router.delete(
    "/workspace/members/{id}",
    operation_id="removeMember",
    status_code=204,
    responses=errors(401, 403, 404, 409, 503),
)
async def remove_member(id: s.Id, session: Session, ctx: Context) -> Response:
    if id != ctx.member_id:
        require_permission(ctx.role, "admin")
    row = await locked_member(session, ctx, id)
    workspace = await session.get(Workspace, ctx.workspace_id)
    assert workspace is not None
    if workspace.personal and workspace.scope_key == f"personal:{row.user_id}":
        raise ApiError(409, "conflict", "The owner of a personal workspace can't be removed")
    await require_admin_remains(session, ctx.workspace_id, row, None)
    audit(session, ctx, "member.removed", row.id, role=row.role)
    row.removed = True
    return Response(status_code=204)
