"""Outbound telephony contracts and the Twilio SDK adapter."""

import asyncio
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Protocol, cast
from urllib.parse import urlencode
from xml.etree.ElementTree import Element, SubElement, tostring

import httpx
from twilio.http.http_client import TwilioHttpClient  # type: ignore[import-untyped]
from twilio.rest import Client  # type: ignore[import-untyped]

from heckle.api.schemas import Heckler as HecklerConfig
from heckle.core.config import Settings
from heckle.gateway.events import EventSink
from heckle.gateway.heckler import PersonaId, speech_timeout_ms
from heckle.gateway.relay import issue_call_token
from heckle.llm import LLMClient
from heckle.telephony.numbers import normalise_number


@dataclass(frozen=True)
class DialCall:
    id: str
    workspace_id: str
    phone: str
    max_seconds: int
    persona: PersonaId = "mind_changer"
    simulated_agent_bug: bool = False
    identity_name: str | None = None
    connection_check: bool = False
    simulated_security_bug: bool = False
    heckler: HecklerConfig | None = None
    scenario_goal: str | None = None


type StatusCallback = Callable[[DialCall, str, str], Awaitable[None]]


class TelephonyProvider(Protocol):
    async def place_call(self, call: DialCall) -> str: ...
    async def hang_up(self, provider_call_id: str) -> None: ...
    async def fetch_recording(self, provider_call_id: str) -> bytes | None: ...


class TwilioTelephony:
    def __init__(self, settings: Settings, client: Client | None = None) -> None:
        self.settings = settings
        self.auth = (settings.twilio_account_sid, settings.twilio_auth_token.get_secret_value())
        self.client = client or Client(*self.auth, http_client=TwilioHttpClient(timeout=10))

    async def place_call(self, call: DialCall) -> str:
        token = issue_call_token(
            self.settings,
            call.id,
            call.persona,
            workspace_id=call.workspace_id,
            max_seconds=call.max_seconds,
            identity_name=call.identity_name,
        )
        url = self.settings.gateway_public_wss.rstrip("/") + "/relay/" + token
        # Build TwiML as XML so callback and relay URLs are encoded safely.
        document = Element("Response")
        if not call.connection_check:
            profile_attributes = {}
            if call.heckler:
                profile_attributes["speechTimeout"] = str(
                    speech_timeout_ms(call.heckler.dials.patience)
                )
                if call.heckler.voice:
                    profile_attributes.update(
                        ttsProvider="Google", voice=call.heckler.voice, ttsLanguage="en-US"
                    )
            SubElement(
                SubElement(document, "Connect"),
                "ConversationRelay",
                {
                    "url": url,
                    "partialPrompts": "true",
                    "includeInPrompt": "turn-state",
                    **profile_attributes,
                },
            )
        else:
            SubElement(document, "Hangup")
        query = urlencode({"workspace_id": call.workspace_id, "call_id": call.id})
        base = self.settings.public_base_url.rstrip("/")
        placed = await asyncio.to_thread(
            self.client.calls.create,
            to=normalise_number(call.phone),
            from_=self.settings.twilio_caller_id,
            twiml=tostring(document, encoding="unicode"),
            record=not call.connection_check,
            recording_channels="dual",
            recording_status_callback=f"{base}/twilio/recording?{query}",
            status_callback=f"{base}/twilio/status?{query}",
            status_callback_event=["initiated", "ringing", "answered", "completed"],
            time_limit=call.max_seconds,
            timeout=min(30, call.max_seconds),
        )
        return cast(str, placed.sid)

    async def hang_up(self, provider_call_id: str) -> None:
        await asyncio.to_thread(self.client.calls(provider_call_id).update, status="completed")

    async def fetch_recording(self, provider_call_id: str) -> bytes | None:
        recordings = await asyncio.to_thread(
            self.client.calls(provider_call_id).recordings.list,
            limit=1,
        )
        if not recordings or recordings[0].status != "completed":
            return None
        return await self.download_recording(recordings[0].sid)

    async def download_recording(self, sid: str) -> bytes:
        if not re.fullmatch(r"RE[0-9a-fA-F]{32}", sid):
            raise ValueError("Invalid recording SID")
        url = f"https://api.twilio.com/2010-04-01/Accounts/{self.auth[0]}/Recordings/{sid}.wav"
        async with httpx.AsyncClient(auth=self.auth, timeout=30) as http:
            response = await http.get(url, params={"RequestedChannels": 2})
            response.raise_for_status()
            return response.content


def create_provider(
    settings: Settings,
    callback: StatusCallback,
    sink: EventSink,
    llm: LLMClient,
) -> TelephonyProvider:
    if settings.telephony_mode == "twilio":
        return TwilioTelephony(settings)
    from heckle.telephony.simulated import SimulatedTelephony

    return SimulatedTelephony(settings, llm, callback, sink)
