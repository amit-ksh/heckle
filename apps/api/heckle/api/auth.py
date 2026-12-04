"""Verify Clerk session tokens and provision workspace membership."""

import asyncio
import hashlib
import hmac
import re
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from time import monotonic, time
from typing import Annotated, Any, Literal, cast

import httpx
import jwt
from fastapi import Depends, Request, Security
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import exists, null, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from heckle.api.dependencies import Session
from heckle.api.errors import ApiError
from heckle.api.permissions import (
    FEATURE_PLANS,
    PERMISSIONS,
    Action,
    Feature,
    Role,
    billing_claims,
    require_feature,
    require_permission,
)
from heckle.core.config import Settings
from heckle.domain.credits import Plan
from heckle.domain.models import ApiKey, AuditLog, CreditGrant, Member, Project, Workspace

bearer = HTTPBearer(auto_error=False, scheme_name="ClerkBearer")
api_key_bearer = HTTPBearer(auto_error=False, scheme_name="WorkspaceApiKeyBearer")
API_KEY_PREFIX = "hk_live_"


@dataclass(frozen=True)
class RequestContext:
    workspace_id: str
    member_id: str
    role: Role
    plan: Plan = "free"
    features: frozenset[Feature] = frozenset()


class ClerkVerifier:
    def __init__(self, settings: Settings, http: httpx.AsyncClient) -> None:
        self.settings = settings
        self.http = http
        self._keys: dict[str, jwt.PyJWK] = {}
        self._expires_at = 0.0
        self._retry_at = 0.0
        self._lock = asyncio.Lock()

    async def _key(self, kid: str) -> jwt.PyJWK:
        async with self._lock:
            now = monotonic()
            if now >= self._retry_at and (now >= self._expires_at or kid not in self._keys):
                self._retry_at = now + 10
                response = await self.http.get(self.settings.clerk_jwks_url)
                response.raise_for_status()
                keys = jwt.PyJWKSet.from_dict(response.json()).keys
                self._keys = {
                    key.key_id: key
                    for key in keys
                    if key.key_id
                    and key.key_type == "RSA"
                    and key.algorithm_name == "RS256"
                    and key.public_key_use in (None, "sig")
                }
                self._expires_at = monotonic() + 300
            if now >= self._expires_at or kid not in self._keys:
                raise jwt.InvalidTokenError("Unknown signing key")
            return self._keys[kid]

    async def verify(self, token: str) -> dict[str, Any]:
        header = jwt.get_unverified_header(token)
        kid = header.get("kid")
        if header.get("alg") != "RS256" or not isinstance(kid, str) or not kid:
            raise jwt.InvalidTokenError("Invalid signing header")
        claims = jwt.decode(
            token,
            await self._key(kid),
            algorithms=["RS256"],
            issuer=self.settings.clerk_issuer
            or self.settings.clerk_jwks_url.split("/.well-known/")[0],
            audience=self.settings.clerk_audience or None,
            leeway=self.settings.clerk_clock_skew_seconds,
            options={
                "require": ["iss", "exp", "nbf", "sub"],
                "verify_aud": bool(self.settings.clerk_audience),
            },
        )
        if (
            not claims["sub"]
            or claims.get("sts") == "pending"
            or (claims.get("azp") is not None and claims["azp"] not in self.settings.cors_origins)
        ):
            raise jwt.InvalidTokenError("Invalid session claims")
        return claims


def clerk_role(value: str) -> Role:
    match value.removeprefix("org:"):
        case "admin":
            return "admin"
        case "member":
            return "tester"
        case _:
            return "viewer"


async def provision_workspace(session: AsyncSession, scope: str, name: str) -> str:
    workspace_id = await session.scalar(select(Workspace.id).where(Workspace.clerk_org_id == scope))
    if workspace_id is not None:
        return workspace_id
    statement = insert(Workspace).values(clerk_org_id=scope, name=name)
    workspace_id = await session.scalar(
        statement.on_conflict_do_nothing(index_elements=[Workspace.clerk_org_id]).returning(
            Workspace.id
        )
    )
    if workspace_id is None:
        workspace_id = await session.scalar(
            select(Workspace.id).where(Workspace.clerk_org_id == scope)
        )
    else:
        session.add(Project(workspace_id=workspace_id, name="Default project"))
    assert workspace_id is not None
    return workspace_id


async def find_member(session: AsyncSession, workspace_id: str, user_id: str) -> Member | None:
    return await session.scalar(
        select(Member)
        .where(Member.workspace_id == workspace_id, Member.clerk_user_id == user_id)
        .execution_options(populate_existing=True)
    )


async def sync_member(
    session: AsyncSession,
    workspace_id: str,
    user_id: str,
    role: Role,
    *,
    event_at: int | None = None,
    removed: bool = False,
    name: str | None = None,
    email: str | None = None,
) -> Member:
    await session.execute(
        select(Workspace.id).where(Workspace.id == workspace_id).with_for_update()
    )
    member = await find_member(session, workspace_id, user_id)
    previous = member.role if member and not member.removed else None
    if member is not None and member.clerk_event_at is not None:
        if (
            event_at is None
            or event_at < member.clerk_event_at
            or (event_at == member.clerk_event_at and (member.removed or not removed))
        ):
            return member
    if member is None:
        member = Member(workspace_id=workspace_id, clerk_user_id=user_id)
        session.add(member)
    member.role, member.removed, member.clerk_event_at = role, removed, event_at
    if event_at is not None:
        member.name, member.email = (None, None) if removed else (name, email)
    await session.flush()
    current = None if removed else role
    if previous != current:
        session.add(
            AuditLog(
                workspace_id=workspace_id,
                actor="clerk" if event_at is not None else member.id,
                action="member.removed" if removed else "member.synced",
                target=member.id,
                details={"previous_role": previous, "role": current},
            )
        )
    return member


async def _session_context(
    session: AsyncSession, claims: dict[str, Any], settings: Settings
) -> RequestContext:
    user_id = claims["sub"]
    org = claims.get("o", {})
    if not isinstance(org, dict):
        raise jwt.InvalidTokenError("Invalid organisation claim")
    org_id = org.get("id", claims.get("org_id"))
    org_role = org.get("rol", claims.get("org_role", ""))
    if org_id is not None and (
        not isinstance(org_id, str)
        or not org_id.startswith("org_")
        or len(org_id) <= 4
        or not isinstance(org_role, str)
    ):
        raise jwt.InvalidTokenError("Invalid organisation claim")
    scope = org_id if org_id else f"personal:{user_id}"
    role = clerk_role(org_role) if org_id else "admin"
    workspace_id = await provision_workspace(
        session, scope, "Organisation workspace" if org_id else "Personal workspace"
    )
    member = await find_member(session, workspace_id, user_id)
    if member is None or (member.clerk_event_at is None and member.role != role):
        member = await sync_member(session, workspace_id, user_id, role)
    if member.removed:
        raise ApiError(403, "forbidden", "Workspace membership was removed", required_role="viewer")
    stored_role = clerk_role(member.role) if member.role != "tester" else "tester"
    precedence = PERMISSIONS["read"]
    effective_role = min(stored_role, role, key=precedence.index)
    require_permission(effective_role, "read")

    plan, features = billing_claims(claims.get("pla"), claims.get("fea"), organization=bool(org_id))
    if plan is None and not features:
        workspace = await session.get(Workspace, workspace_id)
        assert workspace is not None
        if (
            workspace.billing_source is None
            and workspace.plan == "free"
            and workspace.billing_features == []
        ):
            await _clear_legacy_free_snapshot(session, workspace_id)
            await session.refresh(workspace)
        plan, features = workspace_entitlements(workspace, settings)
    else:
        plan = plan or settings.billing_default_plan
        if plan != "team":
            features = features.difference(("ci_gate", "alerts"))
        issued_at = claims.get("iat")
        await observe_billing(
            session,
            workspace_id,
            plan,
            features,
            issued_at * 1000 if type(issued_at) is int else int(time() * 1000),
            source="session",
        )
    return RequestContext(workspace_id, member.id, effective_role, plan, features)


async def get_context(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Security(bearer)],
) -> RequestContext:
    if credentials is None:
        raise ApiError(401, "unauthenticated", "A Clerk bearer token is required")
    if credentials.credentials.startswith(API_KEY_PREFIX):
        raise ApiError(401, "unauthenticated", "A Clerk bearer token is required")
    verifier = cast(ClerkVerifier, request.app.state.clerk)
    if not verifier.settings.clerk_jwks_url:
        raise ApiError(503, "service_unavailable", "Clerk authentication is not configured")
    try:
        claims = await verifier.verify(credentials.credentials)
        sessions: async_sessionmaker[AsyncSession] = request.app.state.sessions
        # A denied operation can still carry a valid Clerk plan downgrade.
        async with sessions.begin() as session:
            return await _session_context(session, claims, verifier.settings)
    except (jwt.PyJWTError, TypeError, ValueError) as exc:
        raise ApiError(401, "unauthenticated", "Invalid or expired Clerk token") from exc
    except httpx.HTTPError as exc:
        raise ApiError(503, "service_unavailable", "Clerk signing keys are unavailable") from exc


PLAN_ORDER: tuple[Plan, ...] = ("free", "pro", "team")


def plan_features(plan: Plan) -> frozenset[Feature]:
    rank = PLAN_ORDER.index(plan)
    return frozenset(f for f, p in FEATURE_PLANS.items() if PLAN_ORDER.index(p) <= rank)


async def observe_billing(
    session: AsyncSession,
    workspace_id: str,
    plan: Plan,
    features: frozenset[Feature],
    observed_at: int,
    expires_at: datetime | None = None,
    *,
    source: Literal["session", "webhook"],
) -> None:
    await session.execute(
        update(Workspace)
        .where(
            Workspace.id == workspace_id,
            or_(
                Workspace.billing_observed_at.is_(None), Workspace.billing_observed_at < observed_at
            ),
        )
        .values(
            plan=plan,
            billing_features=sorted(features),
            billing_observed_at=observed_at,
            billing_expires_at=expires_at,
            billing_source=source,
        )
    )


async def _clear_legacy_free_snapshot(session: AsyncSession, workspace_id: str) -> None:
    # Legacy webhooks also wrote a credit grant with the billing event timestamp.
    webhook_grant = exists().where(
        CreditGrant.workspace_id == Workspace.id,
        CreditGrant.plan == "free",
        CreditGrant.clerk_event_at > 0,
        CreditGrant.clerk_event_at == Workspace.billing_observed_at,
    )
    await session.execute(
        update(Workspace)
        .where(
            Workspace.id == workspace_id,
            Workspace.billing_source.is_(None),
            Workspace.plan == "free",
            Workspace.billing_features == [],
            ~webhook_grant,
        )
        .values(billing_features=null(), billing_observed_at=None, billing_expires_at=None)
    )


def workspace_entitlements(
    workspace: Workspace, settings: Settings
) -> tuple[Plan, frozenset[Feature]]:
    if workspace.billing_features is None:
        plan = settings.billing_default_plan
        return plan, plan_features(plan)
    if workspace.billing_expires_at and workspace.billing_expires_at <= datetime.now(UTC):
        return "free", frozenset()
    return cast(Plan, workspace.plan), frozenset(cast(list[Feature], workspace.billing_features))


def api_key_hash(settings: Settings, secret: str) -> str:
    pepper = settings.api_key_pepper.get_secret_value()
    if not pepper:
        raise ApiError(503, "service_unavailable", "Workspace API keys are not configured")
    return hmac.new(pepper.encode(), secret.encode(), hashlib.sha256).hexdigest()


@asynccontextmanager
async def bearer_context(
    request: Request,
    session: Session,
    credentials: HTTPAuthorizationCredentials | None,
) -> AsyncIterator[RequestContext]:
    settings: Settings = request.app.state.settings
    token = credentials.credentials if credentials else ""
    if not token.startswith(API_KEY_PREFIX):
        yield await get_context(request, credentials)
        return
    invalid = ApiError(401, "unauthenticated", "Invalid or revoked workspace API key")
    if (
        not re.fullmatch(r"hk_live_[A-Za-z0-9_-]{32}", token)
        or not settings.api_key_pepper.get_secret_value()
    ):
        raise invalid
    key = await session.scalar(
        select(ApiKey).where(
            ApiKey.secret_hash == api_key_hash(settings, token), ApiKey.revoked_at.is_(None)
        )
    )
    if key is None:
        raise invalid
    workspace = await session.get(Workspace, key.workspace_id)
    assert workspace is not None
    plan, features = workspace_entitlements(workspace, settings)
    yield RequestContext(workspace.id, key.created_by, "tester", plan, features)
    key.last_used_at = datetime.now(UTC)


async def get_ci_context(
    request: Request,
    session: Session,
    clerk: Annotated[HTTPAuthorizationCredentials | None, Security(bearer)],
    api_key: Annotated[HTTPAuthorizationCredentials | None, Security(api_key_bearer)],
) -> AsyncIterator[RequestContext]:
    async with bearer_context(request, session, api_key or clerk) as ctx:
        yield ctx


async def get_workspace_read_context(
    request: Request,
    session: Session,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Security(bearer)],
) -> AsyncIterator[RequestContext]:
    async with bearer_context(request, session, credentials) as ctx:
        if credentials and credentials.credentials.startswith(API_KEY_PREFIX):
            require_feature(ctx.features, "ci_gate")
        yield ctx


Context = Annotated[RequestContext, Depends(get_context)]
CiContext = Annotated[RequestContext, Depends(get_ci_context, scope="function")]
WorkspaceReadContext = Annotated[
    RequestContext, Depends(get_workspace_read_context, scope="function")
]


def permit(action: Action, feature: Feature | None = None) -> Callable[[Context], None]:
    def check(ctx: Context) -> None:
        require_permission(ctx.role, action)
        if feature:
            require_feature(ctx.features, feature)

    return check
