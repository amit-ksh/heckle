"""Invite people to a workspace and accept those invitations."""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from heckle.api import schemas as s
from heckle.api.auth import (
    Context,
    IdentityContext,
    add_member,
    find_member,
    lock_workspace_row,
    permit,
)
from heckle.api.dependencies import Session
from heckle.api.errors import ApiError, errors, missing
from heckle.api.permissions import Role
from heckle.api.workspace import audit, require_admin_remains, summary
from heckle.core.config import Settings
from heckle.domain.models import AuditLog, Member, Workspace, WorkspaceInvite

INVITE_TTL = timedelta(days=7)

router = APIRouter(tags=["workspace"])


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def pending_criteria() -> tuple[object, ...]:
    return (
        WorkspaceInvite.accepted_at.is_(None),
        WorkspaceInvite.revoked_at.is_(None),
        WorkspaceInvite.expires_at > datetime.now(UTC),
    )


def invite_view(row: WorkspaceInvite) -> s.InviteView:
    return s.InviteView(
        id=row.id,
        email=row.email,
        role=row.role,  # type: ignore[arg-type]
        invited_by=row.invited_by,
        created_at=row.created_at,
        expires_at=row.expires_at,
    )


@router.get(
    "/workspace/invites",
    operation_id="listInvites",
    dependencies=[Depends(permit("admin", "roles"))],
    responses=errors(401, 403, 503),
)
async def list_invites(session: Session, ctx: Context) -> list[s.InviteView]:
    rows = await session.scalars(
        select(WorkspaceInvite)
        .where(WorkspaceInvite.workspace_id == ctx.workspace_id, *pending_criteria())  # type: ignore[arg-type]
        .order_by(WorkspaceInvite.created_at, WorkspaceInvite.id)
    )
    return [invite_view(row) for row in rows]


@router.post(
    "/workspace/invites",
    operation_id="createInvite",
    status_code=201,
    dependencies=[Depends(permit("admin", "roles"))],
    responses=errors(401, 403, 409, 422, 503),
)
async def create_invite(
    body: s.InviteCreate, request: Request, response: Response, session: Session, ctx: Context
) -> s.InviteCreated:
    settings: Settings = request.app.state.settings
    await lock_workspace_row(session, ctx.workspace_id)
    workspace = await session.get(Workspace, ctx.workspace_id)
    assert workspace is not None
    if workspace.personal:
        raise ApiError(409, "conflict", "Personal workspaces can't invite members")
    already = await session.scalar(
        select(Member.id).where(
            Member.workspace_id == ctx.workspace_id,
            Member.removed.is_(False),
            func.lower(Member.email) == body.email,
        )
    )
    if already is not None:
        raise ApiError(409, "conflict", "That person is already a member")
    # Re-inviting a pending email replaces the old invite.
    for old in await session.scalars(
        select(WorkspaceInvite)
        .where(
            WorkspaceInvite.workspace_id == ctx.workspace_id,
            WorkspaceInvite.email == body.email,
            *pending_criteria(),  # type: ignore[arg-type]
        )
        .with_for_update()
    ):
        old.revoked_at = datetime.now(UTC)
    token = secrets.token_urlsafe(32)
    row = WorkspaceInvite(
        workspace_id=ctx.workspace_id,
        email=body.email,
        role=body.role,
        token_hash=token_hash(token),
        invited_by=ctx.member_id,
        expires_at=datetime.now(UTC) + INVITE_TTL,
    )
    session.add(row)
    await session.flush()
    await session.refresh(row, ["created_at"])
    audit(session, ctx, "invite.created", row.id, email=row.email, role=row.role)
    response.headers["Cache-Control"] = "no-store"
    return s.InviteCreated(
        **invite_view(row).model_dump(),
        token=token,
        url=f"{settings.public_web_url.rstrip('/')}/invite/{token}",
    )


@router.delete(
    "/workspace/invites/{id}",
    operation_id="revokeInvite",
    status_code=204,
    dependencies=[Depends(permit("admin", "roles"))],
    responses=errors(401, 403, 404, 409, 503),
)
async def revoke_invite(id: s.Id, session: Session, ctx: Context) -> None:
    row = await session.scalar(
        select(WorkspaceInvite)
        .where(WorkspaceInvite.workspace_id == ctx.workspace_id, WorkspaceInvite.id == id)
        .with_for_update()
    )
    if row is None:
        raise missing("Invite")
    if row.accepted_at is not None:
        raise ApiError(409, "conflict", "The invite was already accepted")
    if row.revoked_at is None:
        row.revoked_at = datetime.now(UTC)
        audit(session, ctx, "invite.revoked", row.id, email=row.email)


async def usable_invite(session: AsyncSession, token: str, *, lock: bool) -> WorkspaceInvite:
    statement = select(WorkspaceInvite).where(WorkspaceInvite.token_hash == token_hash(token))
    row = await session.scalar(
        statement.with_for_update().execution_options(populate_existing=True) if lock else statement
    )
    if row is None:
        raise missing("Invite")
    if row.accepted_at is not None:
        raise ApiError(410, "invite_used", "This invite was already used")
    if row.revoked_at is not None:
        raise ApiError(410, "invite_revoked", "This invite was revoked")
    if row.expires_at <= datetime.now(UTC):
        raise ApiError(410, "invite_expired", "This invite has expired")
    return row


@router.get("/invites/{token}", operation_id="previewInvite", responses=errors(401, 404, 410, 503))
async def preview_invite(
    token: str, session: Session, identity: IdentityContext
) -> s.InvitePreview:
    row = await usable_invite(session, token, lock=False)
    workspace = await session.get(Workspace, row.workspace_id)
    inviter = await session.get(Member, row.invited_by)
    assert workspace is not None
    return s.InvitePreview(
        workspace_name=workspace.name,
        role=row.role,  # type: ignore[arg-type]
        inviter_name=inviter.name if inviter else None,
        expires_at=row.expires_at,
        email_matches=bool(identity.email) and (identity.email or "").lower() == row.email,
    )


@router.post(
    "/invites/{token}/accept",
    operation_id="acceptInvite",
    responses=errors(401, 403, 404, 409, 410, 503),
)
async def accept_invite(
    token: str, request: Request, session: Session, identity: IdentityContext
) -> s.WorkspaceSummary:
    row = await usable_invite(session, token, lock=True)
    if not identity.email or identity.email.lower() != row.email:
        raise ApiError(403, "forbidden", "This invite was sent to a different email address")
    await lock_workspace_row(session, row.workspace_id)
    role: Role = row.role  # type: ignore[assignment]
    existing = await find_member(session, row.workspace_id, identity.user_id)
    if existing is not None:
        await require_admin_remains(session, row.workspace_id, existing, role)
    member = await add_member(session, row.workspace_id, identity, role, actor=None)
    row.accepted_at, row.accepted_by = datetime.now(UTC), member.id
    session.add(
        AuditLog(
            workspace_id=row.workspace_id,
            actor=member.id,
            action="invite.accepted",
            target=row.id,
            details={"role": role},
        )
    )
    workspace = await session.get(Workspace, row.workspace_id)
    assert workspace is not None
    return summary(workspace, role, request.app.state.settings)
