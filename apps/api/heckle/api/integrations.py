"""Service-authenticated telephony callbacks."""

from email.utils import parsedate_to_datetime
from typing import Annotated, cast

from fastapi import APIRouter, Depends, Form, Query, Request, Response, Security
from fastapi.security import APIKeyHeader
from sqlalchemy import select
from starlette.datastructures import FormData
from twilio.request_validator import RequestValidator  # type: ignore[import-untyped]

from heckle.api import schemas as s
from heckle.api.dependencies import Session
from heckle.api.errors import ApiError, errors, missing
from heckle.core.config import Settings
from heckle.domain import models as m
from heckle.domain.repo import RunRepository
from heckle.gateway.heckler import scenario_persona
from heckle.gateway.relay import MAX_CALL_SECONDS
from heckle.telephony.provider import DialCall, answer_twiml
from heckle.workers.queue import enqueue
from heckle.workers.status import (
    ACTIVE,
    append_callback,
    meter_telephony,
    record_provider_status,
    set_status,
)

twilio = APIRouter(tags=["twilio"], responses=errors(401, 403, 404, 422, 503))
signature_header = APIKeyHeader(
    name="X-Twilio-Signature", scheme_name="TwilioSignature", auto_error=False
)
TwilioSignature = Annotated[str | None, Security(signature_header)]
WorkspaceQuery = Annotated[s.Id, Query(description="Workspace encoded in the signed callback URL.")]


async def signed_form(request: Request, signature: TwilioSignature) -> FormData:
    if not signature:
        raise ApiError(403, "invalid_signature", "Twilio signature verification failed")
    settings = cast(Settings, request.app.state.settings)
    token = settings.twilio_auth_token.get_secret_value()
    if not token:
        raise ApiError(503, "service_unavailable", "Twilio callbacks are not configured")
    url = settings.public_base_url.rstrip("/") + request.scope["raw_path"].decode("ascii")
    if query := request.scope["query_string"]:
        url += "?" + query.decode("ascii")
    form = await request.form()
    if not RequestValidator(token).validate(url, form, signature):
        raise ApiError(403, "invalid_signature", "Twilio signature verification failed")
    if settings.twilio_account_sid and form.get("AccountSid") != settings.twilio_account_sid:
        raise ApiError(403, "invalid_signature", "Twilio account does not match")
    return form


SignedForm = Annotated[FormData, Depends(signed_form)]


async def twilio_call(
    session: Session, workspace_id: str, call_sid: str, call_id: str | None
) -> m.Call:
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


def duration(form: FormData, key: str) -> int | None:
    value = form.get(key)
    if isinstance(value, str) and value.isascii() and value.isdecimal() and len(value) <= 6:
        return int(value)
    return None


def answered_by_machine(form: FormData) -> bool:
    return form.get("AnsweredBy") in {
        "machine_start",
        "machine_end_beep",
        "machine_end_silence",
        "machine_end_other",
        "fax",
    }


def recording_start(form: FormData) -> str | None:
    value = form.get("RecordingStartTime")
    if isinstance(value, str):
        try:
            timestamp = parsedate_to_datetime(value)
            if timestamp.tzinfo is not None:
                return timestamp.isoformat()
        except ValueError:
            pass
    return None


@twilio.post(
    "/twilio/answer",
    operation_id="receiveTwilioAnswer",
    response_class=Response,
    responses={200: {"content": {"application/xml": {"schema": {"type": "string"}}}}},
)
async def receive_answer(
    call_sid: Annotated[s.TwilioCallSid, Form(alias="CallSid")],
    request: Request,
    session: Session,
    workspace_id: WorkspaceQuery,
    call_id: s.Id,
    form: SignedForm,
) -> Response:
    call = await twilio_call(session, workspace_id, call_sid, call_id)
    settings: Settings = request.app.state.settings
    redis = request.app.state.redis
    machine = answered_by_machine(form)
    if machine and await append_callback(session, call, "twilio.answer.machine", {}):
        await set_status(session, redis, call, m.CallStatus.VOICEMAIL, settings=settings)
    dial = None
    if not machine and call.status in ACTIVE:
        run = await RunRepository(session, workspace_id).get(call.run_id)
        assert run is not None
        snapshot = call.scenario_snapshot
        dial = DialCall(
            call.id,
            workspace_id,
            snapshot.get("target_number", ""),
            max(
                1,
                min(
                    snapshot.get("max_call_duration_ms", run.max_call_seconds * 1000) // 1000,
                    MAX_CALL_SECONDS,
                ),
            ),
            persona=scenario_persona(snapshot),
            identity_name=snapshot.get("identity", {}).get("name"),
            connection_check=bool(snapshot.get("connection_check")),
            heckler=s.Heckler.model_validate(snapshot["heckler"])
            if snapshot.get("heckler", {}).get("id")
            else None,
        )
    return Response(answer_twiml(settings, dial), media_type="application/xml")


@twilio.post("/twilio/status", operation_id="receiveTwilioStatus")
async def receive_status(
    body: Annotated[s.TwilioStatus, Form()],
    request: Request,
    session: Session,
    workspace_id: WorkspaceQuery,
    form: SignedForm,
    call_id: s.Id | None = None,
) -> s.WebhookAck:
    call = await twilio_call(session, workspace_id, body.call_sid, call_id)
    settings: Settings = request.app.state.settings
    await record_provider_status(
        session,
        request.app.state.redis,
        call,
        body.call_status,
        queue=request.app.state.queue_name,
        settings=settings,
        duration_seconds=duration(form, "CallDuration")
        if settings.telephony_mode == "twilio"
        and body.call_status in {"completed", "canceled", "busy", "failed", "no-answer"}
        else None,
        voicemail=answered_by_machine(form),
    )
    return s.WebhookAck()


@twilio.post("/twilio/recording", operation_id="receiveTwilioRecording")
async def receive_recording(
    body: Annotated[s.TwilioRecording, Form()],
    request: Request,
    session: Session,
    workspace_id: WorkspaceQuery,
    form: SignedForm,
    call_id: s.Id | None = None,
) -> s.WebhookAck:
    call = await twilio_call(session, workspace_id, body.call_sid, call_id)
    started_at = recording_start(form)
    payload = {"recording_sid": body.recording_sid, "recording_status": body.recording_status}
    if started_at is not None:
        payload["recording_start"] = started_at
    created = await append_callback(
        session,
        call,
        f"twilio.recording.{body.recording_status}",
        payload,
        recording_sid=body.recording_sid,
    )
    if (
        created
        and body.recording_status == "completed"
        and call.recording_key is None
        and call.status != m.CallStatus.VOICEMAIL
        and request.app.state.settings.telephony_mode == "twilio"
    ):
        settings: Settings = request.app.state.settings
        if call.recording_duration_seconds is None:
            call.recording_duration_seconds = duration(form, "RecordingDuration")
            if call.ended_at is not None and call.provider_duration_seconds is None:
                await meter_telephony(session, request.app.state.redis, call, settings)
        await enqueue(
            request.app.state.redis,
            "store_recording",
            workspace_id,
            call.id,
            body.recording_sid,
            started_at,
            queue=request.app.state.queue_name,
        )
    return s.WebhookAck()
