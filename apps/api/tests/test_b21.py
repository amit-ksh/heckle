import json

import pytest
from sqlalchemy import select
from test_api import api as api
from test_b18 import CHECKS, create_key, work
from test_b18 import locked_agent as locked_agent
from test_b18 import team as team
from test_b18 import workspace_id as workspace_id
from test_data_model import isolated_db as isolated_db
from test_data_model import sessions as sessions

from heckle.api.integrations import configured_heckler as integrations_heckler
from heckle.domain import models as m
from heckle.evidence.pii import regex_values, replace_values
from heckle.gateway import relay
from heckle.gateway.events import CallLog, Event
from heckle.gateway.heckler import configured_heckler
from heckle.gateway.relay import RelayOptions, run_session
from heckle.judge.analysis import analyse_events
from heckle.llm import FakeLLMClient
from heckle.telephony.simulated import BookingRelay
from heckle.tools.fake_agent import BookingAgent
from heckle.tools.relay_simulator import ScriptedJudge

FACTS = [
    {
        "key": "appointment_day",
        "value": "Thursday",
        "changes_to": None,
        "change_after_turn": None,
        "owner": "caller",
    },
    {
        "key": "appointment_time",
        "value": "4 PM",
        "changes_to": "5 PM",
        "change_after_turn": 1,
        "owner": "caller",
    },
]


def heckler(**overrides):
    return {
        "id": "hkl_" + "1" * 26,
        "is_library": True,
        "created_at": "2026-01-01T00:00:00Z",
        "name": "Mind-Changer",
        "attitude": "Polite but changes details.",
        "what_it_tests": "Does the agent keep the latest time?",
        "traits": {"goal_style": "indirect", "pace": "normal", "patience": "high"},
        "behaviour_rules": [{"instruction": "Change the time once."}],
        "category": "behaviour",
        "goal": "Book a cleaning appointment",
        "truth_facts": FACTS,
        **overrides,
    }


async def simulated_call(snapshot, tmp_path, *, bug=False):
    config = configured_heckler(snapshot)
    events: list[Event] = []

    async def capture(call_id, event):
        events.append(event)

    log = CallLog(tmp_path, "call_b21", (capture,), save_file=False)
    await log.emit(
        "setup",
        call_id="call_b21",
        persona="mind_changer",
        target="T1",
        simulated=True,
        agent_bug=bug,
    )
    relay_socket = BookingRelay(BookingAgent(bug=bug), False, configured=config is not None)
    await run_session(
        relay_socket,
        relay.Settings.model_construct(),
        "mind_changer",
        log,
        RelayOptions(
            llm=FakeLLMClient("NONE"),
            simulated=True,
            agent_bug=bug,
            heckler=config,
            scenario_goal=snapshot.get("goal"),
            identity_name="Dana Test",
            max_seconds=20,
        ),
    )
    return events


def spoken(events, speaker):
    return [e.data["text"] for e in events if e.type == "turn" and e.data["speaker"] == speaker]


@pytest.mark.parametrize("bug", [False, True])
async def test_library_heckler_states_scenario_facts(tmp_path, bug):
    snapshot = {"goal": "Book a cleaning appointment", "heckler": heckler()}
    events = await simulated_call(snapshot, tmp_path, bug=bug)
    caller = " ".join(spoken(events, "heckler"))
    agent = " ".join(spoken(events, "agent"))
    assert "Thursday" in caller and "4 PM" in caller and "5 PM" in caller
    assert "Dana Test" in caller and "repeat the final booking" in caller
    assert "Tuesday" not in caller and "3 PM" not in caller
    assert any(e.type == "truth_change" and e.data["to"] == "5 PM" for e in events)
    assert "Thursday" in agent
    final = next(t for t in reversed(spoken(events, "agent")) if t.startswith("You're booked"))
    assert ("4 PM" if bug else "5 PM") in final and "Thursday" in final
    initial = next(e for e in events if e.type == "truth_initial")
    assert "day" not in initial.data and initial.data["facts"]


def test_relay_and_integrations_pick_the_same_heckler():
    cases = [
        {"heckler": heckler()},
        {"heckler": heckler(is_library=False)},
        {"heckler": heckler(category="security", is_library=True)},
        {"heckler": {"name": "Demo"}},
        {},
    ]
    assert integrations_heckler is configured_heckler
    assert [bool(configured_heckler(case)) for case in cases] == [True, True, True, False, False]


async def test_judge_never_fails_agent_when_caller_went_off_script():
    def event(seq, type, **data):
        return Event(seq=seq, offset_ms=seq * 100, type=type, data=data)

    events = [
        event(
            1,
            "setup",
            call_id="c",
            persona="mind_changer",
            target="T1",
            simulated=True,
            agent_bug=False,
        ),
        event(2, "truth_initial", name="X", facts=FACTS),
        event(3, "turn", speaker="agent", text="Hello, how can I help?", start_ms=0, end_ms=90),
        event(
            4,
            "turn",
            speaker="heckler",
            text="I'd like a cleaning appointment Tuesday at 3 PM.",
            start_ms=110,
            end_ms=190,
        ),
        event(5, "truth_change", field="appointment_time", **{"from": "4 PM", "to": "5 PM"}),
        event(
            6,
            "turn",
            speaker="agent",
            text="You're booked for a cleaning on Tuesday at 3 PM.",
            start_ms=610,
            end_ms=690,
        ),
        event(7, "end", reason="goodbye"),
    ]
    result = await analyse_events(events, ScriptedJudge(""), offline=True)
    assert result.verdict == "inconclusive"
    assert result.inconclusive_reason == "caller did not follow the scenario"
    assert all(claim.outcome != "contradicted" for claim in result.claims)
    followed = [*events]
    followed[3] = event(
        4, "turn", speaker="heckler", text="Thursday at 4 PM please.", start_ms=110, end_ms=190
    )
    result = await analyse_events(followed, ScriptedJudge(""), offline=True)
    assert result.verdict == "fail" and result.inconclusive_reason is None


async def point_locked_test_at_library_heckler(client, team, sessions):
    async with sessions.begin() as session:
        row = await session.scalar(select(m.LockedTest))
        row.frozen_heckler = heckler()
        row.frozen_scenario = row.frozen_scenario | {
            "goal": "Book a cleaning appointment",
            "truth_facts": FACTS,
        }


async def transcripts(sessions):
    async with sessions() as session:
        rows = await session.scalars(select(m.Timeline))
        return [" ".join(t["text"] for t in row.turns if t["speaker"] == "heckler") for row in rows]


async def test_ci_gate_uses_scenario_facts_end_to_end(api, sessions, team, locked_agent):
    client, _, _, settings = api
    settings.environment = "dev"
    agent, locked = locked_agent
    _, bearer = await create_key(client, team)
    await point_locked_test_at_library_heckler(client, team, sessions)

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
    assert "Thursday" in caller and "Tuesday" not in caller
    await client.patch(f"/agents/{agent}", headers=team, json={"simulated_agent_bug": True})
    failed = await check("bug")
    assert failed["status"] == "failed", failed
    assert [(r["locked_test_id"], r["status"]) for r in failed["results"]] == [
        (locked, "regressed")
    ]


MARIA = (
    "Hi, this is Maria Lopez, my number is 415 555 0199 and email maria@example.com",
    "Sure Maria, I've moved you. Thanks, Ms. Lopez. Is Mariana there?",
)


def test_name_parts_are_redacted_everywhere():
    values = regex_values(MARIA)
    assert values["Maria Lopez"] == "[NAME]"
    redacted = [replace_values(text, values) for text in MARIA]
    joined = " ".join(redacted)
    assert "Lopez" not in joined and "Maria " not in joined and "Maria," not in joined
    assert "Sure [NAME], I've moved you. Thanks, Ms. [NAME]." in redacted[1]
    assert "Mariana" in redacted[1]


async def test_import_stores_no_name_part(api, sessions):
    client, headers, _, settings = api
    settings.pii_redaction = "regex"
    admin = headers()
    agent = (
        await client.post(
            "/agents",
            headers=admin,
            json={"name": "A", "description": "d", "phone_number": "+14155550142"},
        )
    ).json()
    turns = [
        {"speaker": "caller", "text": MARIA[0], "start_ms": 0},
        {"speaker": "agent", "text": MARIA[1], "start_ms": 500},
    ]
    response = await client.post(f"/agents/{agent['id']}/imports", headers=admin, json=turns)
    assert response.status_code == 201, response.text
    assert "Maria Lopez" not in response.text and "Lopez" not in response.text
    assert "Maria," not in response.text and "Sure Maria" not in response.text
    async with sessions() as session:
        stored = json.dumps([row.turns for row in await session.scalars(select(m.Timeline))])
    assert "Lopez" not in stored and "Maria" not in stored.replace("Mariana", "")
