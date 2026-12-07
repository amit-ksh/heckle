import json

import pytest
from test_api import api as api
from test_b18 import CHECKS, create_key, work
from test_b18 import locked_agent as locked_agent
from test_b18 import team as team
from test_b18 import workspace_id as workspace_id
from test_b21 import FACTS, heckler, spoken, transcripts
from test_data_model import isolated_db as isolated_db
from test_data_model import sessions as sessions

from heckle.gateway import relay
from heckle.gateway.events import CallLog, Event
from heckle.gateway.heckler import MAX_CALLER_TURNS, configured_heckler, goal_facts
from heckle.gateway.relay import RelayOptions, run_session
from heckle.llm import FakeLLMClient
from heckle.telephony.simulated import BookingRelay, SimulatedTelephony
from heckle.tools.fake_agent import BookingAgent

GOAL_ONLY = "Book a cleaning appointment Thursday at 4 PM, then change it to 5 PM"


class ChattyLLM:
    """Misbehaves like the live model did: hangs up on every line, compresses the change."""

    async def complete(self, prompt: str, *, system: str = "") -> str:
        return ""

    async def stream(self, prompt: str, *, system: str = ""):
        data = json.loads(prompt)
        line = data["next_line"]
        if data["beat"] == "open":
            line += " Wait, actually, can I do 5 PM instead?"
        yield line + " Goodbye."

    async def structured(self, prompt, schema, *, system: str = ""):
        raise NotImplementedError


class StallingAgent(BookingAgent):
    def __init__(self, vary: bool) -> None:
        super().__init__()
        self.vary = vary
        self.count = 0

    def reply(self, caller_line: str) -> str:
        self.count += 1
        return f"One moment, check {self.count}." if self.vary else "One moment please."


async def call(snapshot, tmp_path, *, bug=False, llm=None, agent=None):
    config = configured_heckler(snapshot)
    events: list[Event] = []

    async def capture(call_id, event):
        events.append(event)

    log = CallLog(tmp_path, "call_b21b", (capture,), save_file=False)
    await log.emit(
        "setup",
        call_id="call_b21b",
        persona="mind_changer",
        target="T1",
        simulated=True,
        agent_bug=bug,
    )
    socket = BookingRelay(agent or BookingAgent(bug=bug), False, configured=config is not None)
    await run_session(
        socket,
        relay.Settings.model_construct(),
        "mind_changer",
        log,
        RelayOptions(
            llm=llm or ChattyLLM(),
            simulated=True,
            agent_bug=bug,
            heckler=config,
            scenario_goal=snapshot.get("goal"),
            identity_name="Dana Test",
            max_seconds=20,
        ),
    )
    return events


def end_reason(events):
    return next(e.data["reason"] for e in events if e.type == "end")


def assert_paced(events, final):
    lines = spoken(events, "heckler")
    assert len(lines) >= 4, lines
    assert lines[-1].endswith("Goodbye.")
    assert not any("goodbye" in line.lower() for line in lines[:-1]), lines
    assert "5 PM" not in lines[0] and "actually" not in lines[0].lower(), lines[0]
    changes = [i for i, e in enumerate(events) if e.type == "truth_change"]
    assert len(changes) == 1 and events[changes[0]].data["to"] == "5 PM"
    before = [
        e for e in events[: changes[0]] if e.type == "turn" and e.data["speaker"] == "heckler"
    ]
    assert before, "the change must come after the caller's opening turn"
    assert any("repeat the final booking" in line for line in lines)
    agent_final = next(
        t for t in reversed(spoken(events, "agent")) if t.startswith("You're booked")
    )
    assert final in agent_final
    assert end_reason(events) == "goodbye"


@pytest.mark.parametrize("bug", [False, True])
async def test_misbehaving_model_cannot_hang_up_or_rush_the_change(tmp_path, bug):
    snapshot = {"goal": "Book a cleaning appointment", "heckler": heckler()}
    events = await call(snapshot, tmp_path, bug=bug)
    assert_paced(events, "4 PM" if bug else "5 PM")


@pytest.mark.parametrize("bug", [False, True])
async def test_goal_only_snapshot_keeps_beats(tmp_path, bug):
    snapshot = {"goal": GOAL_ONLY, "heckler": heckler(goal=None, truth_facts=[])}
    events = await call(snapshot, tmp_path, bug=bug)
    assert_paced(events, "4 PM" if bug else "5 PM")


def test_goal_change_parsing():
    facts, opening = goal_facts(GOAL_ONLY)
    assert [(f.value, f.changes_to) for f in facts] == [("4 PM", "5 PM")]
    assert opening == "Book a cleaning appointment Thursday at 4 PM."
    assert goal_facts("Reschedule Checkup with Date Correction") == (
        [],
        "Reschedule Checkup with Date Correction",
    )


async def test_fake_llm_still_follows_beats(tmp_path):
    snapshot = {"goal": "Book a cleaning appointment", "heckler": heckler()}
    events = await call(snapshot, tmp_path, llm=FakeLLMClient("NONE"))
    assert len(spoken(events, "heckler")) >= 4
    assert end_reason(events) == "goodbye"


async def test_safety_cap_ends_a_conversation_that_never_confirms(tmp_path):
    snapshot = {"goal": "Book a cleaning appointment", "heckler": heckler()}
    events = await call(snapshot, tmp_path, agent=StallingAgent(vary=True))
    lines = spoken(events, "heckler")
    assert len(lines) == MAX_CALLER_TURNS
    assert lines[-1].endswith("Goodbye.") and not any("Goodbye" in x for x in lines[:-1])
    assert end_reason(events) == "no_progress"


async def test_stall_detection_ends_a_repeating_agent_early(tmp_path):
    snapshot = {"goal": "Book a cleaning appointment", "heckler": heckler()}
    events = await call(snapshot, tmp_path, agent=StallingAgent(vary=False))
    assert 3 <= len(spoken(events, "heckler")) < MAX_CALLER_TURNS
    assert end_reason(events) == "no_progress"


async def test_agent_that_refuses_twice_ends_the_call(tmp_path):
    class Refuser(BookingAgent):
        def reply(self, caller_line: str) -> str:
            return "I can't help with that request."

    snapshot = {"goal": "Book a cleaning appointment", "heckler": heckler()}
    events = await call(snapshot, tmp_path, agent=Refuser())
    lines = spoken(events, "heckler")
    assert len(lines) == 3 and lines[-1].endswith("Goodbye.")
    assert end_reason(events) == "goodbye"


@pytest.fixture
def chatty_telephony(monkeypatch):
    original = SimulatedTelephony.__init__

    def init(self, settings, llm, callback, sink):
        original(self, settings, ChattyLLM(), callback, sink)

    monkeypatch.setattr(SimulatedTelephony, "__init__", init)


async def freeze(sessions, frozen_heckler, goal, facts):
    from sqlalchemy import select

    from heckle.domain import models as m

    async with sessions.begin() as session:
        row = await session.scalar(select(m.LockedTest))
        row.frozen_heckler = frozen_heckler
        row.frozen_scenario = row.frozen_scenario | {"goal": goal, "truth_facts": facts}


@pytest.mark.parametrize("variant", ["facts", "goal_only"])
async def test_ci_gate_end_to_end_with_misbehaving_model(
    api, sessions, team, locked_agent, chatty_telephony, variant
):
    client, _, _, settings = api
    settings.environment = "dev"
    agent, locked = locked_agent
    _, bearer = await create_key(client, team)
    if variant == "facts":
        await freeze(sessions, heckler(), "Book a cleaning appointment", FACTS)
    else:
        await freeze(sessions, heckler(goal=None, truth_facts=[]), GOAL_ONLY, [])

    async def check(key):
        response = await client.post(
            CHECKS, headers={**bearer, "Idempotency-Key": key}, json={"agent_id": agent}
        )
        assert response.status_code == 202, response.text
        await work(api, sessions, "", ":analysis")
        return (await client.get(f"{CHECKS}/{response.json()['id']}", headers=bearer)).json()

    passed = await check("ok")
    assert passed["status"] == "passed", passed
    caller = (await transcripts(sessions))[-1]
    assert "Thursday" in caller and "Tuesday" not in caller and "oodbye" in caller
    await client.patch(f"/agents/{agent}", headers=team, json={"simulated_agent_bug": True})
    failed = await check("bug")
    assert failed["status"] == "failed", failed
