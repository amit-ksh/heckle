"""Workspace-scoped agent and version endpoints."""

from datetime import UTC, datetime
from typing import Any, cast

import httpx
from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import func, select, tuple_

from heckle.api import schemas as s
from heckle.api.auth import Context, permit
from heckle.api.common import (
    Cursor,
    Limit,
    lock_workspace,
    paginate,
    require,
    require_free_agent_slot,
    safe_phone,
)
from heckle.api.dependencies import Session
from heckle.api.errors import RATE_LIMIT_RESPONSE, ApiError, RateLimited, errors, missing
from heckle.api.runs import calls_by_run, pass_rate, verdict_counts
from heckle.core.config import Settings
from heckle.core.ids import new_id
from heckle.core.outbound import UnsafeTarget, resolve_target
from heckle.core.secrets import SecretsUnavailable, decrypt_secret, encrypt_secret
from heckle.domain import models as m
from heckle.domain.repo import AgentRepository, WorkspaceScopedRepository
from heckle.telephony.chatclient import ChatEndpoint, ChatError, send_chat

router = APIRouter(tags=["agents"], responses=errors(401, 404, 409, 422, 503))


def chat_view(agent: m.Agent) -> s.ChatTarget | None:
    if agent.channel != "chat" or agent.chat_url is None or agent.chat_format is None:
        return None
    return s.ChatTarget(
        url=agent.chat_url,
        format=cast(s.ChatFormat, agent.chat_format),
        model=agent.chat_model,
        has_auth=agent.chat_auth_encrypted is not None,
    )


def chat_endpoint(settings: Settings, agent: m.Agent) -> ChatEndpoint:
    """The chatbot target with its saved key decrypted. Never log or return the result."""
    assert agent.chat_url is not None and agent.chat_format is not None
    auth = (
        decrypt_secret(settings, agent.chat_auth_encrypted) if agent.chat_auth_encrypted else None
    )
    return ChatEndpoint(agent.chat_url, agent.chat_format, agent.chat_model, auth)


def origin(url: str) -> tuple[str, str]:
    parsed = httpx.URL(url)
    return parsed.scheme, parsed.netloc.decode("ascii").lower()


async def chat_fields(
    settings: Settings, target: s.ChatTargetInput, current: m.Agent | None = None
) -> dict[str, Any]:
    try:
        url, _ = await resolve_target(
            target.url, settings, subject="chatbot endpoint", https_only=True
        )
    except UnsafeTarget as exc:
        raise ApiError(422, "validation_error", str(exc)) from exc
    fields: dict[str, Any] = {
        "chat_url": str(url),
        "chat_format": target.format,
        "chat_model": target.model or None,
    }
    if "auth_header" in target.model_fields_set:
        header = target.auth_header.get_secret_value().strip() if target.auth_header else ""
        try:
            fields["chat_auth_encrypted"] = encrypt_secret(settings, header) if header else None
        except SecretsUnavailable as exc:
            raise ApiError(422, "validation_error", str(exc)) from exc
    elif current is not None and (
        current.chat_url is None or origin(current.chat_url) != origin(str(url))
    ):
        # A saved key must never be sent to a different host.
        fields["chat_auth_encrypted"] = None
    return fields


def agent_view(
    agent: m.Agent, version: m.AgentVersion | None, last_run: s.LastRun | None = None
) -> s.Agent:
    authorisation = None
    if agent.authorisation_kind and agent.authorisation_attested_by:
        authorisation = s.Authorisation(
            kind=agent.authorisation_kind,
            attested_by=agent.authorisation_attested_by,
            evidence=(agent.authorisation_evidence or {}).get("note"),
            verified_at=agent.authorisation_verified_at,
        )
    return s.Agent(
        id=agent.id,
        project_id=agent.project_id,
        name=agent.name,
        channel=cast(s.Channel, agent.channel),
        phone_number=agent.phone_number,
        chat=chat_view(agent),
        description=agent.description,
        language=agent.language,
        prompt=agent.prompt,
        simulated_agent_bug=agent.simulated_agent_bug,
        simulated_security_bug=agent.simulated_security_bug,
        authorisation=authorisation,
        latest_version=s.AgentVersion.model_validate(version) if version else None,
        last_run=last_run,
        created_at=agent.created_at,
        updated_at=agent.updated_at,
    )


async def latest_versions(
    session: Session,
    ctx: Context,
    agent_ids: list[str],
) -> dict[str, m.AgentVersion]:
    rank = func.row_number().over(
        partition_by=m.AgentVersion.agent_id,
        order_by=(m.AgentVersion.created_at.desc(), m.AgentVersion.id.desc()),
    )
    ranked = (
        select(m.AgentVersion.id, rank.label("rank"))
        .where(
            m.AgentVersion.workspace_id == ctx.workspace_id,
            m.AgentVersion.agent_id.in_(agent_ids),
        )
        .subquery()
    )
    rows = await session.scalars(
        select(m.AgentVersion)
        .join(ranked, ranked.c.id == m.AgentVersion.id)
        .where(
            m.AgentVersion.workspace_id == ctx.workspace_id,
            ranked.c.rank == 1,
        )
    )
    return {version.agent_id: version for version in rows}


async def agent_views(session: Session, ctx: Context, rows: list[m.Agent]) -> list[s.Agent]:
    if not rows:
        return []
    agent_ids = [row.id for row in rows]
    versions = await latest_versions(session, ctx, agent_ids)
    rank = func.row_number().over(
        partition_by=m.AgentVersion.agent_id,
        order_by=(m.Run.created_at.desc(), m.Run.id.desc()),
    )
    ranked = (
        select(m.Run.id, m.AgentVersion.agent_id, rank.label("rank"))
        .join(m.AgentVersion, m.AgentVersion.id == m.Run.agent_version_id)
        .where(
            m.Run.workspace_id == ctx.workspace_id,
            m.AgentVersion.workspace_id == ctx.workspace_id,
            m.AgentVersion.agent_id.in_(agent_ids),
        )
        .subquery()
    )
    latest = (
        await session.execute(
            select(m.Run, ranked.c.agent_id)
            .join(ranked, ranked.c.id == m.Run.id)
            .where(m.Run.workspace_id == ctx.workspace_id, ranked.c.rank == 1)
        )
    ).all()
    calls = await calls_by_run(session, ctx.workspace_id, [run.id for run, _ in latest])
    last_runs = {}
    for run, agent_id in latest:
        run_calls = calls.get(run.id, [])
        last_runs[agent_id] = s.LastRun(
            id=run.id,
            status=cast(s.RunStatus, run.status),
            pass_rate=pass_rate(verdict_counts(run_calls)),
            started_at=min(
                (call.started_at for call in run_calls if call.started_at is not None),
                default=run.created_at,
            ),
        )
    return [agent_view(row, versions.get(row.id), last_runs.get(row.id)) for row in rows]


@router.get("/agents", operation_id="listAgents")
async def list_agents(
    session: Session,
    ctx: Context,
    cursor: Cursor = None,
    limit: Limit = 20,
) -> s.Page[s.Agent]:
    rows = await AgentRepository(session, ctx.workspace_id).page(cursor, limit + 1)
    page, next_cursor = paginate(rows, limit)
    items = await agent_views(session, ctx, page)
    return s.Page[s.Agent](items=items, next_cursor=next_cursor)


@router.post(
    "/agents",
    operation_id="createAgent",
    dependencies=[Depends(permit("test"))],
    responses=errors(403),
    status_code=201,
)
async def create_agent(
    body: s.AgentCreate, request: Request, session: Session, ctx: Context
) -> s.Agent:
    target: dict[str, Any] = {}
    if body.chat is not None:
        target = await chat_fields(request.app.state.settings, body.chat)
    else:
        assert body.phone_number is not None
        target = {"phone_number": safe_phone(body.phone_number, body.phone_region)}
    project_repo = WorkspaceScopedRepository(session, ctx.workspace_id, m.Project)
    if body.project_id:
        project = await require(project_repo, body.project_id)
    else:
        await lock_workspace(session, ctx)
        defaults = await project_repo.page(None, 1)
        project = defaults[0] if defaults else await project_repo.add(name="Default project")
    agent = await AgentRepository(session, ctx.workspace_id).add(
        project_id=project.id,
        name=body.name,
        channel=body.channel,
        description=body.description,
        language=body.language,
        prompt=body.prompt,
        simulated_agent_bug=body.simulated_agent_bug,
        simulated_security_bug=body.simulated_security_bug,
        **target,
    )
    version = await WorkspaceScopedRepository(session, ctx.workspace_id, m.AgentVersion).add(
        agent_id=agent.id,
        label="v1",
        description=agent.description,
        prompt=agent.prompt,
    )
    return agent_view(agent, version)


@router.get("/agents/{id}", operation_id="getAgent")
async def get_agent(id: s.Id, session: Session, ctx: Context) -> s.Agent:
    agent = await require(AgentRepository(session, ctx.workspace_id), id)
    return (await agent_views(session, ctx, [agent]))[0]


@router.patch(
    "/agents/{id}",
    operation_id="updateAgent",
    dependencies=[Depends(permit("test"))],
    responses=errors(403),
)
async def update_agent(
    id: s.Id, body: s.AgentUpdate, request: Request, session: Session, ctx: Context
) -> s.Agent:
    await lock_workspace(session, ctx)
    repo = AgentRepository(session, ctx.workspace_id)
    agent = await require(repo, id)
    if (body.chat is not None and agent.channel != "chat") or (
        body.phone_number is not None and agent.channel != "voice"
    ):
        raise ApiError(422, "validation_error", "The channel of an agent can't be changed")
    values = body.model_dump(exclude_unset=True, exclude={"phone_region", "phone_number", "chat"})
    changes: dict[str, Any] = {
        key: value for key, value in values.items() if value is not None or key == "prompt"
    }
    if body.chat is not None:
        fields = await chat_fields(request.app.state.settings, body.chat, agent)
        changes.update(fields)
        if fields["chat_url"] != agent.chat_url:
            changes.update(
                authorisation_kind=None,
                authorisation_attested_by=None,
                authorisation_evidence=None,
                authorisation_verified_at=None,
            )
    if body.phone_number is not None:
        phone = safe_phone(body.phone_number, body.phone_region)
        if phone != agent.phone_number:
            changes.update(
                phone_number=phone,
                authorisation_kind=None,
                authorisation_attested_by=None,
                authorisation_evidence=None,
                authorisation_verified_at=None,
            )
    updated = await repo.update(agent.id, **changes)
    assert updated is not None
    return (await agent_views(session, ctx, [updated]))[0]


@router.post(
    "/agents/{id}/authorise",
    operation_id="authoriseAgent",
    dependencies=[Depends(permit("admin"))],
    responses=errors(403),
)
async def authorise_agent(
    id: s.Id,
    body: s.AuthorisationRequest,
    request: Request,
    session: Session,
    ctx: Context,
) -> s.Agent:
    await lock_workspace(session, ctx)
    repo = AgentRepository(session, ctx.workspace_id)
    agent = await require(repo, id)
    settings: Settings = request.app.state.settings
    if agent.channel == "voice":
        safe_phone(agent.phone_number or "", "US")
        if ctx.plan == "free" and settings.telephony_mode == "twilio":
            await require_free_agent_slot(session, agent)
    evidence = {"note": body.evidence} if body.evidence else None
    updated = await repo.update(
        id,
        authorisation_kind=body.kind,
        authorisation_attested_by=ctx.member_id,
        authorisation_evidence=evidence,
        authorisation_verified_at=None,
    )
    assert updated is not None
    await WorkspaceScopedRepository(session, ctx.workspace_id, m.AuditLog).add(
        actor=ctx.member_id,
        action="agent.authorised",
        target=id,
        details={
            "kind": body.kind.value,
            "channel": agent.channel,
            "phone_number": agent.phone_number,
            "chat_url": agent.chat_url,
            "attested_at": datetime.now(UTC).isoformat(),
            "evidence": evidence,
        },
    )
    return (await agent_views(session, ctx, [updated]))[0]


@router.delete(
    "/agents/{id}",
    operation_id="deleteAgent",
    status_code=204,
    dependencies=[Depends(permit("admin"))],
    responses=errors(403),
)
async def delete_agent(id: s.Id, session: Session, ctx: Context) -> Response:
    await lock_workspace(session, ctx)
    agent = await require(AgentRepository(session, ctx.workspace_id), id)
    agent.deleted_at = datetime.now(UTC)
    await WorkspaceScopedRepository(session, ctx.workspace_id, m.AuditLog).add(
        actor=ctx.member_id,
        action="agent.deleted",
        target=id,
    )
    return Response(status_code=204)


@router.get("/agents/{id}/versions", operation_id="listAgentVersions")
async def list_agent_versions(
    id: s.Id, session: Session, ctx: Context, cursor: Cursor = None, limit: Limit = 20
) -> s.Page[s.AgentVersion]:
    await require(AgentRepository(session, ctx.workspace_id), id)
    query = select(m.AgentVersion).where(
        m.AgentVersion.workspace_id == ctx.workspace_id, m.AgentVersion.agent_id == id
    )
    if cursor is not None:
        version = await require(
            WorkspaceScopedRepository(session, ctx.workspace_id, m.AgentVersion), cursor
        )
        if version.agent_id != id:
            raise missing("Agent version")
        query = query.where(
            tuple_(m.AgentVersion.created_at, m.AgentVersion.id)
            < tuple_(version.created_at, version.id)
        )
    rows = (
        await session.scalars(
            query.order_by(m.AgentVersion.created_at.desc(), m.AgentVersion.id.desc()).limit(
                limit + 1
            )
        )
    ).all()
    return s.Page[s.AgentVersion](
        items=[s.AgentVersion.model_validate(version) for version in rows[:limit]],
        next_cursor=rows[limit - 1].id if len(rows) > limit else None,
    )


@router.post(
    "/agents/{id}/versions",
    operation_id="createAgentVersion",
    dependencies=[Depends(permit("test"))],
    responses=errors(403),
    status_code=201,
)
async def create_version(
    id: s.Id,
    body: s.VersionCreate,
    session: Session,
    ctx: Context,
) -> s.AgentVersion:
    agent = await AgentRepository(session, ctx.workspace_id).get(id, lock=True)
    if agent is None:
        raise missing("Agent")
    repo = WorkspaceScopedRepository(session, ctx.workspace_id, m.AgentVersion)
    labels = {version.label for version in await repo.list(m.AgentVersion.agent_id == id)}
    if body.label in labels:
        raise ApiError(409, "conflict", "This version label is already in use")
    next_number = (
        max(
            (
                int(label[1:])
                for label in labels
                if label[1:].isascii()
                and label.startswith("v")
                and label[1:].isdigit()
                and len(label) < 12
            ),
            default=0,
        )
        + 1
    )
    version = await repo.add(
        agent_id=id,
        label=body.label or f"v{next_number}",
        notes=body.notes,
        description=agent.description,
        prompt=agent.prompt,
    )
    return s.AgentVersion.model_validate(version)


@router.post(
    "/agents/{id}/chat-message",
    operation_id="sendAgentChatMessage",
    dependencies=[Depends(permit("test"))],
    responses={**errors(403, 502), 429: RATE_LIMIT_RESPONSE},
)
async def send_chat_message(
    id: s.Id, body: s.ChatMessageRequest, request: Request, session: Session, ctx: Context
) -> s.ChatMessageReply:
    agent = await require(AgentRepository(session, ctx.workspace_id), id)
    if agent.channel != "chat":
        raise ApiError(422, "validation_error", "Only chatbot agents can receive messages")
    if (
        agent.authorisation_kind not in (m.AuthorisationKind.OWNED, m.AuthorisationKind.PERMISSION)
        or not agent.authorisation_attested_by
    ):
        raise ApiError(
            403, "not_authorised_number", "Attest ownership or permission before testing"
        )
    settings: Settings = request.app.state.settings
    key = f"{settings.redis_key_prefix}heckle:chat-message:{ctx.workspace_id}"
    async with request.app.state.redis.pipeline() as pipe:
        count, _, ttl = await pipe.incr(key).expire(key, 60, nx=True).ttl(key).execute()
    if count > 20:
        raise RateLimited("Chat message limit exceeded for this workspace", max(1, ttl))
    endpoint = chat_endpoint(settings, agent)
    try:
        reply = await send_chat(
            settings, endpoint, [message.model_dump() for message in body.messages], new_id("cht")
        )
    except ChatError as exc:
        raise ApiError(502, "chat_agent_error", exc.message) from None
    return s.ChatMessageReply(reply=reply.text, latency_ms=reply.latency_ms)
