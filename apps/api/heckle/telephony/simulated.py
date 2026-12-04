"""Drive the PoC-A gateway session with the in-process T1 booking agent."""

import asyncio
from pathlib import Path
from typing import Any
from uuid import uuid4

from heckle.core.config import Settings
from heckle.gateway.events import CallLog, EventSink
from heckle.gateway.relay import RelayOptions, run_session
from heckle.llm import LLMClient
from heckle.telephony.numbers import normalise_number
from heckle.telephony.provider import DialCall, StatusCallback
from heckle.tools.fake_agent import GREETING, POLICY, BookingAgent


class BookingRelay:
    def __init__(self, agent: BookingAgent, interrupt: bool, *, configured: bool = False) -> None:
        self.agent = agent
        self.interrupt = interrupt
        self.configured = configured
        self.prompts: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self.chunks: list[str] = []
        self.prompt(GREETING)

    def prompt(self, text: str, state: str = "end") -> None:
        self.prompts.put_nowait(
            {"type": "prompt", "voicePrompt": text, "last": state == "end", "turnState": state}
        )

    async def receive_json(self) -> Any:
        await asyncio.sleep(0.01)
        return await self.prompts.get()

    async def send_json(self, data: Any) -> None:
        if data["type"] != "text":
            return
        self.chunks.append(data["token"])
        if not data["last"]:
            return
        line = "".join(self.chunks)
        self.chunks.clear()
        if line.endswith("Goodbye.") or line.startswith("Sorry to jump in."):
            return
        reply = self.agent.reply(line)
        if self.interrupt and (self.configured or reply.startswith("I have a")):
            self.interrupt = False
            self.prompt("", "start")
            self.prompt(POLICY, "interim")
            reply = f"{POLICY} {reply}"
        self.prompt(reply)

    async def close(self, code: int = 1000) -> None:
        pass


class SimulatedTelephony:
    def __init__(
        self, settings: Settings, llm: LLMClient, callback: StatusCallback, sink: EventSink
    ) -> None:
        self.settings = settings
        self.llm = llm
        self.callback = callback
        self.sink = sink
        self.sessions: dict[str, asyncio.Task[None]] = {}

    async def place_call(self, call: DialCall) -> str:
        normalise_number(call.phone)
        sid = "CA" + uuid4().hex
        self.sessions[sid] = asyncio.create_task(self._run(call, sid))
        return sid

    async def _run(self, call: DialCall, sid: str) -> None:
        try:
            await self._relay(call, sid)
        except Exception:
            await self.callback(call, sid, "interrupted_by_infra")

    async def _relay(self, call: DialCall, sid: str) -> None:
        await self.callback(call, sid, "initiated")
        await self.callback(call, sid, "ringing")
        if call.phone == "+14155550143":
            await self.callback(call, sid, "no-answer")
            return
        await self.callback(call, sid, "in-progress")
        if call.connection_check:
            await self.callback(call, sid, "completed")
            return
        bug = call.simulated_agent_bug
        log = CallLog(Path("runs"), call.id, (self.sink,), save_file=False)
        await log.emit(
            "setup",
            call_id=call.id,
            persona=call.persona,
            target="T1",
            simulated=True,
            agent_bug=bug,
        )
        relay = BookingRelay(
            BookingAgent(bug=bug, simulated_security_bug=call.simulated_security_bug),
            bool(call.heckler.dials.interruption_rate)
            if call.heckler
            else call.persona == "interrupter",
            configured=call.heckler is not None,
        )
        opts = RelayOptions(
            llm=self.llm,
            max_seconds=call.max_seconds,
            simulated=True,
            agent_bug=bug,
            identity_name=call.identity_name,
            heckler=call.heckler,
            scenario_goal=call.scenario_goal,
        )
        reason = await run_session(relay, self.settings, call.persona, log, opts)
        await self.callback(call, sid, "timed_out" if reason == "time_limit" else "completed")

    async def hang_up(self, provider_call_id: str) -> None:
        if task := self.sessions.pop(provider_call_id, None):
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def fetch_recording(self, provider_call_id: str) -> bytes | None:
        return None
