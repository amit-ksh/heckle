"""Verify Amplify sign-in tokens and resolve the caller's workspace."""

import asyncio
import hashlib
import hmac
import re
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from time import monotonic
from typing import Annotated, Any, cast

import httpx
import jwt
from fastapi import Depends, Request, Security
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from heckle.api.dependencies import Session
from heckle.api.errors import ApiError
from heckle.api.permissions import (
    FEATURE_PLANS,
    Action,
    Feature,
    Role,
    require_feature,
    require_permission,
)
from heckle.core.config import Settings
from heckle.domain.credits import Plan
from heckle.domain.models import ApiKey, AuditLog, Member, Project, Workspace

bearer = HTTPBearer(auto_error=False, scheme_name="AmplifyBearer")
api_key_bearer = HTTPBearer(auto_error=False, scheme_name="WorkspaceApiKeyBearer")
API_KEY_PREFIX = "hk_live_"
WORKSPACE_HEADER = "X-Heckle-Workspace"
PERSONAL_WORKSPACE_NAME = "Personal workspace"
TOKEN_REQUIRED = "A sign-in token is required"


@dataclass(frozen=True)
class RequestContext:
    workspace_id: str
    member_id: str
    role: Role
    plan: Plan = "free"
    features: frozenset[Feature] = frozenset()


@dataclass(frozen=True)
class Identity:
    """The signed-in user as described by the verified token."""

    user_id: str
    email: str | None = None
    name: str | None = None


class AmplifyAuthVerifier:
    def __init__(self, settings: Settings, http: httpx.AsyncClient) -> None:
        self.settings = settings
        self.http = http
        self._keys: dict[str, jwt.PyJWK] = {}
        self._expires_at = 0.0
        self._retry_at = 0.0
        self._lock = asyncio.Lock()

    @property
    def jwks_url(self) -> str:
        return f"{self.settings.auth_issuer.rstrip('/')}/auth/jwks"

    async def _key(self, kid: str) -> jwt.PyJWK:
        async with self._lock:
            now = monotonic()
            if now >= self._retry_at and (now >= self._expires_at or kid not in self._keys):
                self._retry_at = now + 10
                response = await self.http.get(self.jwks_url)
                response.raise_for_status()
                keys: dict[str, jwt.PyJWK] = {}
                for entry in response.json()["keys"]:
                    if (
                        entry.get("kty") == "EC"
                        and entry.get("crv") == "P-256"
                        and entry.get("alg", "ES256") == "ES256"
                        and entry.get("use", "sig") == "sig"
                        and isinstance(entry.get("kid"), str)
                        and entry["kid"]
                    ):
                        keys[entry["kid"]] = jwt.PyJWK.from_dict(entry, algorithm="ES256")
                self._keys = keys
                self._expires_at = monotonic() + 300
            if now >= self._expires_at or kid not in self._keys:
                raise jwt.InvalidTokenError("Unknown signing key")
            return self._keys[kid]

    async def verify(self, token: str) -> dict[str, Any]:
        header = jwt.get_unverified_header(token)
        kid = header.get("kid")
        if header.get("alg") != "ES256" or not isinstance(kid, str) or not kid:
            raise jwt.InvalidTokenError("Invalid signing header")
        claims = jwt.decode(
            token,
            await self._key(kid),
            algorithms=["ES256"],
            issuer=self.settings.auth_issuer,
            audience=self.settings.auth_issuer,
            leeway=self.settings.auth_clock_skew_seconds,
            options={"require": ["iss", "aud", "exp", "iat", "sub"]},
        )
        if not isinstance(claims["sub"], str) or not claims["sub"]:
            raise jwt.InvalidTokenError("Invalid session claims")
        if claims.get("role") != "authenticated":
            raise jwt.InvalidTokenError("Invalid session role")
        return claims


def identity_from(claims: dict[str, Any]) -> Identity:
    def text(key: str) -> str | None:
        value = claims.get(key)
        return value.strip() or None if isinstance(value, str) else None

    return Identity(claims["sub"], text("email"), text("name"))


async def provision_workspace(
    session: AsyncSession, scope_key: str, name: str, *, personal: bool = False
) -> str:
    workspace_id = await session.scalar(
        select(Workspace.id).where(Workspace.scope_key == scope_key)
    )
    if workspace_id is not None:
        return workspace_id
    statement = insert(Workspace).values(scope_key=scope_key, name=name, personal=personal)
    workspace_id = await session.scalar(
        statement.on_conflict_do_nothing(index_elements=[Workspace.scope_key]).returning(
            Workspace.id
        )
    )
    if workspace_id is None:
        workspace_id = await session.scalar(
            select(Workspace.id).where(Workspace.scope_key == scope_key)
        )
    else:
        session.add(Project(workspace_id=workspace_id, name="Default project"))
    assert workspace_id is not None
    return workspace_id


async def create_team_workspace(session: AsyncSession, name: str) -> Workspace:
    workspace = Workspace(name=name)
    session.add(workspace)
    await session.flush()
    session.add(Project(workspace_id=workspace.id, name="Default project"))
    return workspace


async def find_member(session: AsyncSession, workspace_id: str, user_id: str) -> Member | None:
    return await session.scalar(
        select(Member)
        .where(Member.workspace_id == workspace_id, Member.user_id == user_id)
        .execution_options(populate_existing=True)
    )


def refresh_profile(member: Member, identity: Identity) -> None:
    if identity.name and member.name != identity.name:
        member.name = identity.name
    if identity.email and member.email != identity.email:
        member.email = identity.email


async def add_member(
    session: AsyncSession, workspace_id: str, identity: Identity, role: Role, *, actor: str | None
) -> Member:
    """Create or reactivate a member. The caller holds the workspace row lock."""
    member = await find_member(session, workspace_id, identity.user_id)
    previous = None if member is None or member.removed else member.role
    if member is None:
        member = Member(workspace_id=workspace_id, user_id=identity.user_id, role=role)
        session.add(member)
    member.role, member.removed = role, False
    refresh_profile(member, identity)
    await session.flush()
    if previous != role:
        session.add(
            AuditLog(
                workspace_id=workspace_id,
                actor=actor or member.id,
                action="member.added",
                target=member.id,
                details={"previous_role": previous, "role": role},
            )
        )
    return member


async def lock_workspace_row(session: AsyncSession, workspace_id: str) -> None:
    await session.execute(
        select(Workspace.id).where(Workspace.id == workspace_id).with_for_update()
    )


async def personal_workspace(session: AsyncSession, identity: Identity) -> tuple[Workspace, Member]:
    """The caller's personal workspace, provisioned with them as admin on first use."""
    workspace_id = await provision_workspace(
        session, f"personal:{identity.user_id}", PERSONAL_WORKSPACE_NAME, personal=True
    )
    member = await find_member(session, workspace_id, identity.user_id)
    if member is None or member.removed or member.role != "admin":
        await lock_workspace_row(session, workspace_id)
        member = await add_member(session, workspace_id, identity, "admin", actor=None)
    refresh_profile(member, identity)
    workspace = await session.get(Workspace, workspace_id)
    assert workspace is not None
    return workspace, member


async def _session_context(
    session: AsyncSession, identity: Identity, workspace_id: str | None, settings: Settings
) -> RequestContext:
    if workspace_id is None:
        workspace, member = await personal_workspace(session, identity)
    else:
        found = await session.get(Workspace, workspace_id)
        existing = await find_member(session, workspace_id, identity.user_id) if found else None
        if found is None or existing is None or existing.removed:
            raise ApiError(
                403,
                "forbidden",
                "You are not a member of this workspace",
                required_role="viewer",
            )
        workspace, member = found, existing
        refresh_profile(member, identity)
    role = cast(Role, member.role)
    require_permission(role, "read")
    plan, features = workspace_entitlements(workspace, settings)
    return RequestContext(workspace.id, member.id, role, plan, features)


async def get_identity(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Security(bearer)],
) -> Identity:
    if credentials is None or credentials.credentials.startswith(API_KEY_PREFIX):
        raise ApiError(401, "unauthenticated", TOKEN_REQUIRED)
    verifier = cast(AmplifyAuthVerifier, request.app.state.auth)
    if not verifier.settings.auth_issuer:
        raise ApiError(503, "service_unavailable", "Sign-in is not configured")
    try:
        return identity_from(await verifier.verify(credentials.credentials))
    except (jwt.PyJWTError, TypeError, ValueError, KeyError) as exc:
        raise ApiError(401, "unauthenticated", "Invalid or expired sign-in token") from exc
    except httpx.HTTPError as exc:
        raise ApiError(503, "service_unavailable", "Sign-in keys are unavailable") from exc


IdentityContext = Annotated[Identity, Depends(get_identity)]


async def get_context(request: Request, identity: IdentityContext) -> RequestContext:
    """Resolve the workspace from the optional X-Heckle-Workspace header."""
    requested = request.headers.get(WORKSPACE_HEADER, "").strip() or None
    sessions: async_sessionmaker[AsyncSession] = request.app.state.sessions
    settings: Settings = request.app.state.settings
    async with sessions.begin() as session:
        return await _session_context(session, identity, requested, settings)


PLAN_ORDER: tuple[Plan, ...] = ("free", "pro", "team")


def plan_features(plan: Plan) -> frozenset[Feature]:
    rank = PLAN_ORDER.index(plan)
    return frozenset(f for f, p in FEATURE_PLANS.items() if PLAN_ORDER.index(p) <= rank)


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
        yield await get_context(request, await get_identity(request, credentials))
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
    token: Annotated[HTTPAuthorizationCredentials | None, Security(bearer)],
    api_key: Annotated[HTTPAuthorizationCredentials | None, Security(api_key_bearer)],
) -> AsyncIterator[RequestContext]:
    async with bearer_context(request, session, api_key or token) as ctx:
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
