"""Authenticated ConversationRelay WebSocket and per-call lifecycle."""

import asyncio
import hashlib
import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any, Literal, Protocol, cast
from uuid import uuid4

import jwt
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import (
    AnyHttpUrl,
    BaseModel,
    Field,
    NonNegativeInt,
    StrictBool,
    TypeAdapter,
    model_validator,
)
from redis.asyncio import Redis
from twilio.request_validator import RequestValidator  # type: ignore[import-untyped]

from heckle.api.schemas import Heckler as HecklerConfig
from heckle.api.schemas import RelayEnd, RelaySetup
from heckle.core.config import Settings
from heckle.core.logging import timing
from heckle.domain import models as m
from heckle.domain.repo import CallRepository
from heckle.gateway.events import CallLog, EventSink
from heckle.gateway.heckler import (
    PERSONAS,
    Heckler,
    PersonaId,
    ProfileHeckler,
    configured_heckler,
    load_persona,
)
from heckle.gateway.streams import stream_sink
from heckle.llm import LLMClient, create_llm_client

router = APIRouter(tags=["gateway"])
MAX_CALL_SECONDS = 180
_AUDIENCE = "heckle-relay"
_MAX_TOKEN_SECONDS = 300
_INTERNAL_CALL = re.compile(r"call_[0-9A-Z]{26}")
_CALL_SID = re.compile(r"CA[0-9a-fA-F]{32}")


class Prompt(BaseModel):
    type: Literal["prompt"]
    text: Annotated[str, Field(alias="voicePrompt", max_length=8_192)]
    last: StrictBool
    turn_state: Literal["start", "interim", "end"] | None = Field(None, alias="turnState")
    lang: str | None = None

    @model_validator(mode="after")
    def consistent_turn_state(self) -> "Prompt":
        if self.turn_state is not None and self.last != (self.turn_state == "end"):
            raise ValueError("Prompt last flag does not match turnState")
        return self


class Interrupt(BaseModel):
    type: Literal["interrupt"]
    utterance: str = Field(alias="utteranceUntilInterrupt")
    duration_ms: NonNegativeInt = Field(alias="durationUntilInterruptMs")


class Dtmf(BaseModel):
    type: Literal["dtmf"]
    digit: str = Field(pattern=r"^[0-9*#]$")


class RelayError(BaseModel):
    type: Literal["error"]
    description: str


class Info(BaseModel):
    type: Literal["info"]
    name: str
    value: dict[str, object]


class Text(BaseModel):
    type: Literal["text"] = "text"
    token: str
    last: bool


class Play(BaseModel):
    type: Literal["play"] = "play"
    source: AnyHttpUrl
    loop: Annotated[int, Field(ge=0, le=1000)] = 1
    preemptible: StrictBool = False
    interruptible: StrictBool = True


_INPUT = TypeAdapter(
    Annotated[Prompt | Interrupt | Dtmf | RelayError | Info, Field(discriminator="type")]
)
RELAY_OPERATION = {
    "operationId": "relayConversation",
    "tags": ["gateway"],
    "summary": "ConversationRelay WebSocket",
    "parameters": [
        {"name": "call_token", "in": "path", "required": True, "schema": {"type": "string"}}
    ],
    "security": [{"TwilioSignature": []}],
    "messages": {
        "inbound": {
            "oneOf": [
                model.model_json_schema()
                for model in (RelaySetup, Prompt, Interrupt, Dtmf, RelayError, Info)
            ]
        },
        "outbound": {"oneOf": [model.model_json_schema() for model in (Text, RelayEnd, Play)]},
    },
}


@dataclass(frozen=True)
class RelayOptions:
    llm: LLMClient | None = None
    sinks: tuple[EventSink, ...] = ()
    run_root: Path = Path("runs")
    max_seconds: float = MAX_CALL_SECONDS
    simulated: bool = False
    agent_bug: bool | None = None
    identity_name: str | None = None
    heckler: HecklerConfig | None = None
    scenario_goal: str | None = None
    exchange_limit: int | None = None
    channel: Literal["voice", "chat"] = "voice"


class AgentError(Exception):
    """The chatbot stopped answering; the session ends with reason agent_error."""


def issue_call_token(
    settings: Settings,
    call_sid: str,
    persona: PersonaId,
    *,
    expires_in: int = 120,
    workspace_id: str | None = None,
    max_seconds: int = MAX_CALL_SECONDS,
    identity_name: str | None = None,
) -> str:
    secret = settings.relay_token_secret.get_secret_value()
    if (
        not secret
        or not (_INTERNAL_CALL if workspace_id else _CALL_SID).fullmatch(call_sid)
        or persona not in PERSONAS
        or not 0 < expires_in <= _MAX_TOKEN_SECONDS
    ):
        raise ValueError("Invalid relay token configuration")
    return jwt.encode(
        {
            "aud": _AUDIENCE,
            "sub": call_sid,
            "jti": call_sid if workspace_id else uuid4().hex,
            "exp": int(datetime.now(UTC).timestamp()) + expires_in,
            "persona": persona,
            "workspace_id": workspace_id,
            "max_seconds": max_seconds,
            "identity_name": identity_name,
        },
        secret,
        algorithm="HS256",
    )


@router.websocket("/relay/{call_token}", name="relayConversation")
async def relay_conversation(websocket: WebSocket, call_token: str) -> None:
    settings = cast(Settings, websocket.app.state.settings)
    secret = settings.relay_token_secret.get_secret_value()
    twilio_secret = settings.twilio_auth_token.get_secret_value()
    signature = websocket.headers.get("x-twilio-signature")
    url = settings.gateway_public_wss.rstrip("/") + websocket.scope["raw_path"].decode("ascii")
    query = websocket.scope["query_string"].decode("ascii")
    suffix = f"?{query}" if query else ""
    if (
        not secret
        or not twilio_secret
        or not signature
        or not any(
            RequestValidator(twilio_secret).validate(candidate + suffix, {}, signature)
            for candidate in (url, f"{url}/")
        )
    ):
        await websocket.close(code=1008)
        return
    try:
        claims = jwt.decode(
            call_token,
            secret,
            algorithms=["HS256"],
            audience=_AUDIENCE,
            options={"require": ["exp", "jti", "sub"]},
        )
        call_sid = claims["sub"]
        workspace_id = claims.get("workspace_id")
        persona = claims.get("persona", "mind_changer")
        remaining = claims["exp"] - int(datetime.now(UTC).timestamp())
        if (
            type(remaining) is not int
            or not 0 < remaining <= _MAX_TOKEN_SECONDS
            or not (_INTERNAL_CALL if workspace_id else _CALL_SID).fullmatch(call_sid)
            or not claims["jti"]
            or persona not in PERSONAS
        ):
            raise ValueError("Invalid relay token")
    except (jwt.PyJWTError, TypeError, ValueError):
        await websocket.close(code=1008)
        return
    key = hashlib.sha256(claims["jti"].encode()).hexdigest()
    redis: Redis[bytes] = websocket.app.state.redis
    if not await redis.set(
        f"{settings.redis_key_prefix}heckle:relay:{key}", "used", nx=True, ex=remaining
    ):
        await websocket.close(code=1008)
        return
    opts: RelayOptions = getattr(websocket.app.state, "relay_options", RelayOptions())
    await websocket.accept()
    try:
        async with asyncio.timeout(5):
            raw_setup = await websocket.receive_json()
            setup = RelaySetup.model_validate(raw_setup)
        if (not workspace_id and setup.call_sid != call_sid) or (
            settings.twilio_account_sid and setup.account_sid != settings.twilio_account_sid
        ):
            await websocket.close(code=1008)
            return
        if workspace_id:
            async with websocket.app.state.sessions.begin() as session:
                repo = CallRepository(session, workspace_id)
                call = await repo.get(call_sid, lock=True)
                if (
                    call is None
                    or call.status not in (m.CallStatus.DIALING, m.CallStatus.IN_CALL)
                    or call.twilio_call_sid not in (None, setup.call_sid)
                ):
                    await websocket.close(code=1008)
                    return
                call.twilio_call_sid = setup.call_sid
            opts = RelayOptions(
                sinks=(stream_sink(redis, settings.redis_key_prefix),),
                max_seconds=claims["max_seconds"],
                identity_name=claims.get("identity_name"),
                heckler=configured_heckler(call.scenario_snapshot),
                scenario_goal=call.scenario_snapshot.get("goal"),
            )
        log = CallLog(opts.run_root, call_sid, opts.sinks, save_file=not workspace_id)
    except WebSocketDisconnect:
        return
    except (TimeoutError, ValueError, FileExistsError):
        await websocket.close(code=1008)
        return
    await log.emit(
        "setup",
        call_id=call_sid,
        persona=persona,
        target="T1" if opts.simulated else "twilio",
        simulated=opts.simulated,
        agent_bug=opts.agent_bug,
        started_at=datetime.now(UTC).isoformat(),
    )
    await run_session(websocket, settings, cast(PersonaId, persona), log, opts)


class RelaySocket(Protocol):
    async def receive_json(self) -> Any: ...
    async def send_json(self, data: Any) -> None: ...
    async def close(self, code: int = 1000) -> None: ...


async def run_session(
    websocket: RelaySocket, settings: Settings, persona: PersonaId, log: CallLog, opts: RelayOptions
) -> str:
    async def send_text(token: str, last: bool) -> None:
        await websocket.send_json(Text(token=token, last=last).model_dump())
        await log.emit("text", token=token, last=last)

    profile = load_persona(persona)
    if opts.identity_name:
        profile = profile.model_copy(
            update={"identity": profile.identity.model_copy(update={"name": opts.identity_name})}
        )
    llm = opts.llm or create_llm_client(settings)
    runtime: Heckler
    truth = profile.identity.model_dump(mode="json")
    if opts.heckler is None:
        runtime = Heckler(profile, llm, log, send_text)
    else:
        runtime = ProfileHeckler(
            opts.heckler,
            profile,
            llm,
            log,
            send_text,
            opts.scenario_goal,
            simulate=opts.simulated,
            channel=opts.channel,
        )
        for key in ("day", "time", "service"):
            truth.pop(key)
        truth["facts"] = [fact.model_dump(mode="json") for fact in opts.heckler.truth_facts]
    await log.emit("truth_initial", **truth)
    reason = "gateway_error"
    disconnected = False
    close_code = 1000
    try:
        with timing(
            "relay_turn_loop", call_id=log.call_id, persona=persona, simulated=opts.simulated
        ):
            async with asyncio.timeout(min(opts.max_seconds, MAX_CALL_SECONDS)):
                exchanges = 0
                ended: str | None = None
                if opts.channel == "chat":
                    assert isinstance(runtime, ProfileHeckler)
                    ended = await runtime.open()
                    reason = ended or reason
                while ended is None:
                    try:
                        raw = await websocket.receive_json()
                        message = _INPUT.validate_python(raw)
                    except ValueError:
                        reason = "invalid_message"
                        close_code = 1008
                        break
                    await log.emit(f"relay_{message.type}", message=raw)
                    if not isinstance(message, Prompt):
                        continue
                    end_reason: str | None = await runtime.prompt(
                        message.text, last=message.last, start=message.turn_state == "start"
                    )
                    exchanges += bool(message.last and message.text.strip())
                    if (
                        opts.exchange_limit is not None
                        and exchanges + runtime.interrupted >= opts.exchange_limit
                    ):
                        end_reason = end_reason or "preview_complete"
                    if end_reason:
                        reason = end_reason
                        # Relay may still be speaking the final text; it provides no playback ACK.
                        if not opts.simulated and opts.channel == "voice":
                            await asyncio.sleep(1.6)
                        break
    except AgentError:
        reason = "agent_error"
    except TimeoutError:
        reason = "time_limit"
    except WebSocketDisconnect:
        reason = "disconnected"
        disconnected = True
    finally:
        await log.emit("name_status", asked=runtime.asked_name, delivered=runtime.named)
        await log.emit("end", reason=reason)
        if not disconnected:
            try:
                if close_code == 1000:
                    await websocket.send_json(
                        RelayEnd(handoffData=json.dumps({"reason": reason})).model_dump(
                            by_alias=True
                        )
                    )
                await websocket.close(code=close_code)
            except WebSocketDisconnect:
                pass
    return reason
