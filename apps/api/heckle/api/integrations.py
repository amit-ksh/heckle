"""Service-authenticated callbacks, public intake and relay handshake."""

import asyncio
import hashlib
import re
from datetime import UTC, datetime
from typing import Annotated, cast

import jwt
from fastapi import APIRouter, Form, Query, Request, Security, WebSocket, WebSocketDisconnect
from fastapi.security import APIKeyHeader
from redis.asyncio import Redis
from sqlalchemy import func, select
from twilio.request_validator import RequestValidator  # type: ignore[import-untyped]

from heckle.api import fixtures
from heckle.api import schemas as s
from heckle.api.common import safe_phone
from heckle.api.dependencies import Session
from heckle.api.errors import ApiError, errors, missing
from heckle.core.config import Settings
from heckle.domain import models as m
from heckle.domain.repo import CallRepository, WorkspaceScopedRepository

twilio = APIRouter(tags=["twilio"], responses=errors(401, 404, 422, 503))
public = APIRouter(tags=["public"], responses=errors(403, 404, 422, 429, 503))
relay = APIRouter(tags=["gateway"])
signature_header = APIKeyHeader(
    name="X-Twilio-Signature", scheme_name="TwilioSignature", auto_error=False
)
TwilioSignature = Annotated[str | None, Security(signature_header)]
WorkspaceQuery = Annotated[s.Id, Query(description="Workspace encoded in the signed callback URL.")]
_TWILIO_STATUSES = {
    "queued": m.CallStatus.QUEUED,
    "initiated": m.CallStatus.DIALING,
    "ringing": m.CallStatus.DIALING,
    "in-progress": m.CallStatus.IN_CALL,
    "completed": m.CallStatus.JUDGING,
    "no-answer": m.CallStatus.NO_ANSWER,
    "busy": m.CallStatus.COULDNT_CONNECT,
    "failed": m.CallStatus.COULDNT_CONNECT,
    "canceled": m.CallStatus.CANCELLED,
}
_TRANSITIONS = {
    m.CallStatus.QUEUED: frozenset(_TWILIO_STATUSES.values()) - {m.CallStatus.QUEUED},
    m.CallStatus.DIALING: frozenset(_TWILIO_STATUSES.values())
    - {m.CallStatus.QUEUED, m.CallStatus.DIALING},
    m.CallStatus.IN_CALL: {
        m.CallStatus.JUDGING,
        m.CallStatus.COULDNT_CONNECT,
        m.CallStatus.CANCELLED,
    },
}


def public_digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


@public.post("/public/heckle-me", operation_id="requestPublicHeckle", status_code=202)
async def request_public_heckle(body: s.PublicHeckleRequest, request: Request) -> s.PublicHeckle:
    phone = safe_phone(body.phone_number, body.phone_region)
    if body.heckler_id not in {fixtures.fixture_id("hkl", index) for index in range(1, 8)}:
        raise missing("Library heckler")
    redis: Redis[bytes] = request.app.state.redis
    proof = await redis.getdel(f"heckle:verified-phone:{public_digest(body.verification_token)}")
    if proof != phone.encode():
        raise ApiError(403, "not_authorised_number", "Verify ownership of this phone number")
    client_ip = request.client.host if request.client else "unknown"
    day = datetime.now(UTC).date().isoformat()
    keys = [f"heckle:public:{day}:{public_digest(value)}" for value in (phone, client_ip)]
    async with redis.pipeline() as pipe:
        for key in keys:
            pipe.incr(key).expire(key, 86400)
        number_count, _, ip_count, _ = await pipe.execute()
    if number_count > 1 or ip_count > 5:
        raise ApiError(429, "plan_limit", "Public call limit reached for today")
    return fixtures.PUBLIC_HECKLE


async def twilio_call(
    request: Request,
    signature: str | None,
    session: Session,
    workspace_id: str,
    call_sid: str,
) -> m.Call:
    settings = cast(Settings, request.app.state.settings)
    token = settings.twilio_auth_token.get_secret_value()
    if not token:
        raise ApiError(503, "service_unavailable", "Twilio callbacks are not configured")
    url = f"{settings.public_base_url.rstrip('/')}{request.url.path}"
    if request.url.query:
        url += f"?{request.url.query}"
    form = await request.form()
    if not signature or not RequestValidator(token).validate(url, form, signature):
        raise ApiError(401, "invalid_signature", "Twilio signature verification failed")
    if settings.twilio_account_sid and form.get("AccountSid") != settings.twilio_account_sid:
        raise ApiError(401, "invalid_signature", "Twilio account does not match")
    call = await session.scalar(
        select(m.Call)
        .where(m.Call.workspace_id == workspace_id, m.Call.twilio_call_sid == call_sid)
        .with_for_update(),
    )
    if call is None:
        raise missing("Call")
    return call


async def append_callback(
    session: Session,
    call: m.Call,
    event_type: str,
    payload: dict[str, str],
) -> bool:
    events = WorkspaceScopedRepository(session, call.workspace_id, m.CallEvent)
    duplicate = await events.page(
        None, 1, m.CallEvent.call_id == call.id, m.CallEvent.type == event_type
    )
    if duplicate:
        return False
    seq = await session.scalar(
        select(func.coalesce(func.max(m.CallEvent.seq), 0)).where(
            m.CallEvent.workspace_id == call.workspace_id,
            m.CallEvent.call_id == call.id,
        )
    )
    await events.add(
        call_id=call.id,
        seq=(seq or 0) + 1,
        type=event_type,
        offset_ms=0,
        payload=payload,
    )
    return True


@twilio.post("/twilio/status", operation_id="receiveTwilioStatus")
async def receive_status(
    body: Annotated[s.TwilioStatus, Form()],
    request: Request,
    session: Session,
    workspace_id: WorkspaceQuery,
    signature: TwilioSignature,
) -> s.WebhookAck:
    call = await twilio_call(request, signature, session, workspace_id, body.call_sid)
    event_type = f"twilio.status.{body.call_status}"
    is_new = await append_callback(session, call, event_type, {"call_status": body.call_status})
    next_status = _TWILIO_STATUSES[body.call_status]
    if is_new and next_status in _TRANSITIONS.get(call.status, ()):
        updates: dict[str, object] = {"status": next_status}
        if next_status == m.CallStatus.IN_CALL:
            updates["started_at"] = datetime.now(UTC)
        elif next_status != m.CallStatus.DIALING:
            updates["ended_at"] = datetime.now(UTC)
        await CallRepository(session, workspace_id).update(call.id, **updates)
    return s.WebhookAck()


@twilio.post("/twilio/recording", operation_id="receiveTwilioRecording")
async def receive_recording(
    body: Annotated[s.TwilioRecording, Form()],
    request: Request,
    session: Session,
    workspace_id: WorkspaceQuery,
    signature: TwilioSignature,
) -> s.WebhookAck:
    call = await twilio_call(request, signature, session, workspace_id, body.call_sid)
    await append_callback(
        session,
        call,
        f"twilio.recording.{body.recording_status}",
        {"recording_sid": body.recording_sid, "recording_status": body.recording_status},
    )
    return s.WebhookAck()


RELAY_OPERATION = {
    "operationId": "relayConversation",
    "tags": ["gateway"],
    "summary": "ConversationRelay WebSocket v0 handshake",
    "parameters": [
        {"name": "call_token", "in": "path", "required": True, "schema": {"type": "string"}}
    ],
    "security": [{"TwilioSignature": []}],
    "messages": {
        "inbound": s.RelaySetup.model_json_schema(),
        "outbound": s.RelayEnd.model_json_schema(),
    },
}


@relay.websocket("/relay/{call_token}", name="relayConversation")
async def relay_conversation(websocket: WebSocket, call_token: str) -> None:
    settings = cast(Settings, websocket.app.state.settings)
    secret = settings.relay_token_secret.get_secret_value()
    twilio_secret = settings.twilio_auth_token.get_secret_value()
    signature = websocket.headers.get("x-twilio-signature")
    url = f"{settings.gateway_public_wss.rstrip('/')}{websocket.url.path}"
    if (
        not secret
        or not twilio_secret
        or not signature
        or not RequestValidator(twilio_secret).validate(url, {}, signature)
    ):
        await websocket.close(code=1008)
        return
    try:
        claims = jwt.decode(
            call_token,
            secret,
            algorithms=["HS256"],
            audience="heckle-relay",
            options={"require": ["exp", "jti", "sub"]},
        )
        remaining = claims["exp"] - int(datetime.now(UTC).timestamp())
        if not 0 < remaining <= 300 or not re.fullmatch(r"CA[0-9a-fA-F]{32}", claims["sub"]):
            raise jwt.InvalidTokenError("Invalid relay token")
    except (jwt.PyJWTError, TypeError, ValueError):
        await websocket.close(code=1008)
        return
    redis: Redis[bytes] = websocket.app.state.redis
    if not await redis.set(
        f"heckle:relay:{public_digest(claims['jti'])}", "used", nx=True, ex=remaining
    ):
        await websocket.close(code=1008)
        return
    await websocket.accept()
    try:
        async with asyncio.timeout(5):
            setup = s.RelaySetup.model_validate(await websocket.receive_json())
        if setup.call_sid != claims["sub"]:
            await websocket.close(code=1008)
            return
        await websocket.send_json(s.RelayEnd().model_dump(mode="json"))
        await websocket.close()
    except WebSocketDisconnect:
        return
    except (TimeoutError, ValueError):
        await websocket.close(code=1008)
