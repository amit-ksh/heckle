"""Authenticated ConversationRelay WebSocket and per-call lifecycle."""

import asyncio
import hashlib
import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Literal, cast
from uuid import uuid4

import jwt
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field, NonNegativeInt, StrictBool, TypeAdapter
from redis.asyncio import Redis
from twilio.request_validator import RequestValidator  # type: ignore[import-untyped]

from heckle.api.schemas import RelayEnd, RelaySetup
from heckle.core.config import Settings
from heckle.gateway.events import CallLog, EventSink
from heckle.gateway.heckler import PERSONAS, Heckler, PersonaId, load_persona
from heckle.llm import LLMClient, create_llm_client

router = APIRouter(tags=["gateway"])
MAX_CALL_SECONDS = 180
_AUDIENCE = "heckle-relay"
_MAX_TOKEN_SECONDS = 300
_CALL_SID = re.compile(r"CA[0-9a-fA-F]{32}")


class Prompt(BaseModel):
    type: Literal["prompt"]
    text: Annotated[str, Field(alias="voicePrompt", max_length=8_192)]
    last: StrictBool
    turn_state: Literal["start", "interim", "end"] | None = Field(None, alias="turnState")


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
        "outbound": {"oneOf": [Text.model_json_schema(), RelayEnd.model_json_schema()]},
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


def issue_call_token(
    settings: Settings, call_sid: str, persona: PersonaId, *, expires_in: int = 120
) -> str:
    secret = settings.relay_token_secret.get_secret_value()
    if (
        not secret
        or not _CALL_SID.fullmatch(call_sid)
        or persona not in PERSONAS
        or not 0 < expires_in <= _MAX_TOKEN_SECONDS
    ):
        raise ValueError("Invalid relay token configuration")
    return jwt.encode(
        {
            "aud": _AUDIENCE,
            "sub": call_sid,
            "jti": uuid4().hex,
            "exp": int(datetime.now(UTC).timestamp()) + expires_in,
            "persona": persona,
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
    url = f"{settings.gateway_public_wss.rstrip('/')}{websocket.url.path}"
    if websocket.url.query:
        url += f"?{websocket.url.query}"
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
            audience=_AUDIENCE,
            options={"require": ["exp", "jti", "sub"]},
        )
        call_sid = claims["sub"]
        persona = claims.get("persona", "mind_changer")
        remaining = claims["exp"] - int(datetime.now(UTC).timestamp())
        if (
            type(remaining) is not int
            or not 0 < remaining <= _MAX_TOKEN_SECONDS
            or not _CALL_SID.fullmatch(call_sid)
            or not claims["jti"]
            or persona not in PERSONAS
        ):
            raise ValueError("Invalid relay token")
    except (jwt.PyJWTError, TypeError, ValueError):
        await websocket.close(code=1008)
        return
    key = hashlib.sha256(claims["jti"].encode()).hexdigest()
    redis: Redis[bytes] = websocket.app.state.redis
    if not await redis.set(f"heckle:relay:{key}", "used", nx=True, ex=remaining):
        await websocket.close(code=1008)
        return
    opts: RelayOptions = getattr(websocket.app.state, "relay_options", RelayOptions())
    await websocket.accept()
    try:
        async with asyncio.timeout(5):
            raw_setup = await websocket.receive_json()
            setup = RelaySetup.model_validate(raw_setup)
        if setup.call_sid != call_sid or (
            settings.twilio_account_sid
            and raw_setup.get("accountSid") != settings.twilio_account_sid
        ):
            await websocket.close(code=1008)
            return
        log = CallLog(opts.run_root, call_sid, opts.sinks)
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
    )
    await run_session(websocket, settings, cast(PersonaId, persona), log, opts)


async def run_session(
    websocket: WebSocket, settings: Settings, persona: PersonaId, log: CallLog, opts: RelayOptions
) -> None:
    async def send_text(token: str, last: bool) -> None:
        await websocket.send_json(Text(token=token, last=last).model_dump())
        await log.emit("text", token=token, last=last)

    runtime = Heckler(
        load_persona(persona), opts.llm or create_llm_client(settings), log, send_text
    )
    await log.emit("truth_initial", **runtime.truth.model_dump(mode="json"))
    reason = "gateway_error"
    disconnected = False
    close_code = 1000
    try:
        async with asyncio.timeout(min(opts.max_seconds, MAX_CALL_SECONDS)):
            while True:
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
                end_reason = await runtime.prompt(
                    message.text, last=message.last, start=message.turn_state == "start"
                )
                if end_reason:
                    reason = end_reason
                    # Relay may still be speaking the final text; it provides no playback ACK.
                    if not opts.simulated:
                        await asyncio.sleep(1.6)
                    break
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
