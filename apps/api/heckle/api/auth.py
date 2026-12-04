"""Verify Clerk session tokens and provision workspace membership."""

import asyncio
from dataclasses import dataclass
from time import monotonic
from typing import Annotated, Any, cast

import httpx
import jwt
from fastapi import Depends, Request, Security
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from heckle.api.dependencies import Session
from heckle.api.errors import ApiError
from heckle.core.config import Settings
from heckle.domain.models import Member, Project, Workspace

bearer = HTTPBearer(auto_error=False, scheme_name="ClerkBearer")


@dataclass(frozen=True)
class RequestContext:
    workspace_id: str
    member_id: str
    role: str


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


async def _membership(session: AsyncSession, claims: dict[str, Any]) -> RequestContext:
    user_id = claims["sub"]
    org = claims.get("o", {})
    if not isinstance(org, dict):
        raise jwt.InvalidTokenError("Invalid organisation claim")
    org_id = org.get("id", claims.get("org_id"))
    org_role = org.get("rol", claims.get("org_role", "member"))
    if org_id is not None and (
        not isinstance(org_id, str)
        or not org_id.startswith("org_")
        or len(org_id) <= 4
        or not isinstance(org_role, str)
        or not org_role
    ):
        raise jwt.InvalidTokenError("Invalid organisation claim")
    scope = org_id if org_id else f"personal:{user_id}"
    role = org_role.removeprefix("org:") if org_id else "owner"
    workspace_id = await session.scalar(select(Workspace.id).where(Workspace.clerk_org_id == scope))
    if workspace_id is None:
        statement = insert(Workspace).values(
            clerk_org_id=scope, name="Organisation workspace" if org_id else "Personal workspace"
        )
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
    member = await session.scalar(
        select(Member).where(Member.workspace_id == workspace_id, Member.clerk_user_id == user_id)
    )
    if member is not None and member.role == role:
        return RequestContext(workspace_id, member.id, role)
    statement = insert(Member).values(workspace_id=workspace_id, clerk_user_id=user_id, role=role)
    member_id = await session.scalar(
        statement.on_conflict_do_update(
            index_elements=[Member.workspace_id, Member.clerk_user_id],
            set_={"role": role},
        ).returning(Member.id)
    )
    assert member_id is not None
    return RequestContext(workspace_id, member_id, role)


async def get_context(
    request: Request,
    session: Session,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Security(bearer)],
) -> RequestContext:
    if credentials is None:
        raise ApiError(401, "unauthenticated", "A Clerk bearer token is required")
    verifier = cast(ClerkVerifier, request.app.state.clerk)
    if not verifier.settings.clerk_jwks_url:
        raise ApiError(503, "service_unavailable", "Clerk authentication is not configured")
    try:
        return await _membership(session, await verifier.verify(credentials.credentials))
    except (jwt.PyJWTError, TypeError, ValueError) as exc:
        raise ApiError(401, "unauthenticated", "Invalid or expired Clerk token") from exc
    except httpx.HTTPError as exc:
        raise ApiError(503, "service_unavailable", "Clerk signing keys are unavailable") from exc


Context = Annotated[RequestContext, Depends(get_context)]
