"""Run a conversation with a customer's text chatbot through the relay session."""

import asyncio
from pathlib import Path
from typing import Any
from uuid import uuid4

import structlog

from heckle.core.config import Settings
from heckle.gateway.events import CallLog, EventSink
from heckle.gateway.relay import AgentError, RelayOptions, run_session
from heckle.llm import LLMClient
from heckle.telephony.chatclient import ChatEndpoint, ChatError, ChatReply, send_chat
from heckle.telephony.provider import DialCall, StatusCallback

log = structlog.get_logger(__name__)


class ChatRelay:
    """Looks like a relay socket: heckler messages go out, chatbot replies come back as prompts."""

    def __init__(
        self,
        settings: Settings,
        endpoint: ChatEndpoint,
        session_id: str,
        events: CallLog,
        on_first_reply: Any,
    ) -> None:
        self.settings = settings
        self.endpoint = endpoint
        self.session_id = session_id
        self.events = events
        self.on_first_reply = on_first_reply
        self.history: list[dict[str, str]] = []
        self.chunks: list[str] = []
        self.pending: asyncio.Task[ChatReply] | None = None
        self.replies = 0

    async def _ask(self, messages: list[dict[str, str]]) -> ChatReply:
        try:
            return await send_chat(self.settings, self.endpoint, messages, self.session_id)
        except ChatError as exc:
            if not exc.retryable:
                raise
            return await send_chat(self.settings, self.endpoint, messages, self.session_id)

    async def receive_json(self) -> Any:
        task, self.pending = self.pending, None
        if task is None:
            return {}
        try:
            reply = await task
        except ChatError as exc:
            await self.events.emit("agent_error", failure=exc.kind, error=exc.message)
            raise AgentError from None
        self.history.append({"role": "assistant", "content": reply.text})
        self.replies += 1
        if self.replies == 1:
            await self.on_first_reply()
        return {"type": "prompt", "voicePrompt": reply.text, "last": True, "turnState": "end"}

    async def send_json(self, data: Any) -> None:
        if data["type"] != "text":
            return
        self.chunks.append(data["token"])
        if not data["last"]:
            return
        message = "".join(self.chunks)
        self.chunks.clear()
        self.history.append({"role": "user", "content": message})
        self.pending = asyncio.create_task(self._ask(list(self.history)))

    async def close(self, code: int = 1000) -> None:
        # The closing line is delivered; wait briefly for the chatbot to take it, ignore its reply.
        if self.pending is not None:
            await asyncio.wait({self.pending}, timeout=5)
            self.pending.cancel()
            await asyncio.gather(self.pending, return_exceptions=True)
            self.pending = None


class ChatTelephony:
    def __init__(
        self, settings: Settings, llm: LLMClient, callback: StatusCallback, sink: EventSink
    ) -> None:
        self.settings = settings
        self.llm = llm
        self.callback = callback
        self.sink = sink
        self.sessions: dict[str, asyncio.Task[None]] = {}

    async def place_call(self, call: DialCall) -> str:
        if call.chat is None:
            raise ValueError("A chat call needs a chatbot endpoint")
        sid = "chat_" + uuid4().hex
        self.sessions[sid] = asyncio.create_task(self._run(call, sid, call.chat))
        return sid

    async def _run(self, call: DialCall, sid: str, endpoint: ChatEndpoint) -> None:
        try:
            await self.callback(call, sid, "initiated")
            if call.connection_check:
                await self._check(call, sid, endpoint)
            else:
                await self._conversation(call, sid, endpoint)
        except Exception:
            log.warning("chat_session_failed", call_id=call.id)
            await self.callback(call, sid, "interrupted_by_infra")

    async def _check(self, call: DialCall, sid: str, endpoint: ChatEndpoint) -> None:
        try:
            await send_chat(
                self.settings, endpoint, [{"role": "user", "content": "Hello"}], call.id
            )
        except ChatError:
            await self.callback(call, sid, "failed")
            return
        await self.callback(call, sid, "in-progress")
        await self.callback(call, sid, "completed")

    async def _conversation(self, call: DialCall, sid: str, endpoint: ChatEndpoint) -> None:
        if call.heckler is None:
            raise ValueError("A chat conversation needs a heckler")
        events = CallLog(Path("runs"), call.id, (self.sink,), save_file=False)
        await events.emit(
            "setup",
            call_id=call.id,
            persona=call.persona,
            target="chat",
            channel="chat",
            simulated=False,
            agent_bug=None,
        )

        async def answered() -> None:
            await self.callback(call, sid, "in-progress")

        relay = ChatRelay(self.settings, endpoint, call.id, events, answered)
        opts = RelayOptions(
            llm=self.llm,
            max_seconds=call.max_seconds,
            identity_name=call.identity_name,
            heckler=call.heckler,
            scenario_goal=call.scenario_goal,
            channel="chat",
        )
        reason = await run_session(relay, self.settings, call.persona, events, opts)
        if reason == "agent_error" and relay.replies == 0:
            await self.callback(call, sid, "failed")
        else:
            await self.callback(call, sid, "timed_out" if reason == "time_limit" else "completed")

    async def hang_up(self, provider_call_id: str) -> None:
        if task := self.sessions.pop(provider_call_id, None):
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def fetch_recording(self, provider_call_id: str) -> bytes | None:
        return None
