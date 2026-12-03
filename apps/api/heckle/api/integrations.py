"""Service-authenticated callbacks, public intake and relay handshake."""

import hashlib
from datetime import UTC, datetime
from typing import Annotated, cast

from fastapi import APIRouter, Form, Query, Request, Security
from fastapi.security import APIKeyHeader
from redis.asyncio import Redis
from sqlalchemy import select
from twilio.request_validator import RequestValidator  # type: ignore[import-untyped]

from heckle.api import schemas as s
from heckle.api.common import safe_phone
from heckle.api.dependencies import Session
from heckle.api.errors import ApiError, errors, missing
from heckle.core.config import Settings
from heckle.core.ids import new_id
from heckle.domain import models as m
from heckle.domain.seed import STARTER_HECKLER_IDS
from heckle.workers.queue import enqueue
from heckle.workers.status import append_callback, record_provider_status

twilio = APIRouter(tags=["twilio"], responses=errors(401, 404, 422, 503))
public = APIRouter(tags=["public"], responses=errors(403, 404, 422, 429, 503))
signature_header = APIKeyHeader(
    name="X-Twilio-Signature", scheme_name="TwilioSignature", auto_error=False
)
TwilioSignature = Annotated[str | None, Security(signature_header)]
WorkspaceQuery = Annotated[s.Id, Query(description="Workspace encoded in the signed callback URL.")]


def public_digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


@public.post("/public/heckle-me", operation_id="requestPublicHeckle", status_code=202)
async def request_public_heckle(body: s.PublicHeckleRequest, request: Request) -> s.PublicHeckle:
    phone = safe_phone(body.phone_number, body.phone_region)
    if body.heckler_id not in STARTER_HECKLER_IDS:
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
    return s.PublicHeckle(id=new_id("call"))


async def twilio_call(
    request: Request,
    signature: str | None,
    session: Session,
    workspace_id: str,
    call_sid: str,
    call_id: str | None,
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
    target = m.Call.twilio_call_sid == call_sid
    if call_id:
        target = (m.Call.id == call_id) & (
            m.Call.twilio_call_sid.is_(None) | (m.Call.twilio_call_sid == call_sid)
        )
    call = await session.scalar(
        select(m.Call).where(m.Call.workspace_id == workspace_id, target).with_for_update()
    )
    if call is None:
        raise missing("Call")
    call.twilio_call_sid = call_sid
    return call


@twilio.post("/twilio/status", operation_id="receiveTwilioStatus")
async def receive_status(
    body: Annotated[s.TwilioStatus, Form()],
    request: Request,
    session: Session,
    workspace_id: WorkspaceQuery,
    signature: TwilioSignature,
    call_id: s.Id | None = None,
) -> s.WebhookAck:
    call = await twilio_call(request, signature, session, workspace_id, body.call_sid, call_id)
    await record_provider_status(
        session,
        request.app.state.redis,
        call,
        body.call_status,
        queue=request.app.state.queue_name,
    )
    return s.WebhookAck()


@twilio.post("/twilio/recording", operation_id="receiveTwilioRecording")
async def receive_recording(
    body: Annotated[s.TwilioRecording, Form()],
    request: Request,
    session: Session,
    workspace_id: WorkspaceQuery,
    signature: TwilioSignature,
    call_id: s.Id | None = None,
) -> s.WebhookAck:
    call = await twilio_call(request, signature, session, workspace_id, body.call_sid, call_id)
    await append_callback(
        session,
        call,
        f"twilio.recording.{body.recording_status}",
        {"recording_sid": body.recording_sid, "recording_status": body.recording_status},
    )
    if (
        body.recording_status == "completed"
        and call.recording_key is None
        and request.app.state.settings.telephony_mode == "twilio"
    ):
        await enqueue(
            request.app.state.redis,
            "store_recording",
            workspace_id,
            call.id,
            body.recording_sid,
            queue=request.app.state.queue_name,
        )
    return s.WebhookAck()
