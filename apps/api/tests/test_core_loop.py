import asyncio
import json
import sys
from dataclasses import replace
from datetime import UTC, datetime
from unittest.mock import MagicMock
from xml.etree import ElementTree

import jwt
import pytest
from arq.worker import Worker
from sqlalchemy import select
from test_api import api as api
from test_data_model import isolated_db as isolated_db
from test_data_model import sessions as sessions

from heckle.api import schemas as s
from heckle.core.config import Settings
from heckle.domain.models import CallEvent, Workspace
from heckle.telephony.provider import DialCall, TwilioTelephony, answer_twiml


async def test_twilio_dials_with_signed_relay_and_dual_channel():
    sdk = MagicMock()
    sdk.calls.create.return_value.sid = "CA" + "1" * 32
    provider = TwilioTelephony(
        Settings(
            _env_file=None,
            relay_token_secret="x" * 32,
            twilio_caller_id="+14155550142",
            gateway_public_wss="wss://relay.example",
        ),
        sdk,
    )
    call = DialCall("call_" + "2" * 26, "wsp_" + "1" * 26, "+14155550143", 30)
    assert await provider.place_call(call) == sdk.calls.create.return_value.sid
    args = sdk.calls.create.call_args.kwargs
    assert args["record"] is True and args["recording_channels"] == "dual"
    assert args["to"] == call.phone and args["time_limit"] == 30
    assert args["url"] == (
        f"{provider.settings.public_base_url}/twilio/answer?"
        f"workspace_id={call.workspace_id}&call_id={call.id}"
    )
    relay = ElementTree.fromstring(answer_twiml(provider.settings, call)).find(
        "./Connect/ConversationRelay"
    )
    assert relay is not None
    url = relay.attrib["url"]
    assert url.startswith("wss://relay.example/relay/")
    claims = jwt.decode(
        url.rsplit("/", 1)[1], "x" * 32, algorithms=["HS256"], audience="heckle-relay"
    )
    assert claims["sub"] == call.id and claims["workspace_id"] == call.workspace_id
    assert args["status_callback_event"] == ["initiated", "ringing", "answered", "completed"]
    custom = s.Heckler(
        id=f"hkl_{12:026d}",
        is_library=False,
        created_at=datetime.now(UTC),
        name="Custom",
        attitude="Friendly",
        what_it_tests="Booking",
        traits=s.HecklerTraits(goal_style="booking", pace="steady", patience="high"),
        behaviour_rules=[s.BehaviourRule(instruction="Ask for an appointment.")],
        voice="en-US-Wavenet-F",
        dials=s.HecklerDials(patience=10),
    )
    twiml = answer_twiml(provider.settings, replace(call, heckler=custom))
    relay = ElementTree.fromstring(twiml).find("./Connect/ConversationRelay")
    assert relay is not None
    assert relay.attrib["voice"] == "en-US-Wavenet-F"
    assert relay.attrib["ttsProvider"] == "Google"
    assert relay.attrib["ttsLanguage"] == "en-US"
    assert relay.attrib["speechTimeout"] == "1600"
    await provider.hang_up(sdk.calls.create.return_value.sid)
    sdk.calls.return_value.update.assert_called_once_with(status="completed")


@pytest.mark.parametrize(
    ("phone", "contradicted"), [("+14155550141", True), ("+14155550142", False)]
)
async def test_core_loop(api, sessions, phone, contradicted, monkeypatch):
    from heckle.telephony.simulated import SimulatedTelephony
    from heckle.workers.limits import reserve
    from heckle.workers.queue import enqueue, job_key
    from heckle.workers.worker import worker_options

    client, headers, _, settings = api
    auth = headers()
    app = client._transport.app
    dial_queue = app.state.queue_name

    async def work(worker_settings=settings):
        for queue in (dial_queue, f"{dial_queue}:analysis"):
            worker = Worker(
                **worker_options(worker_settings, sessions, queue_name=queue),
                burst=True,
                poll_delay=0.01,
                handle_signals=sys.platform == "win32",
            )
            try:
                await worker.async_run()
                assert worker.jobs_failed == 0
            finally:
                await worker.close()

    agent = (
        await client.post(
            "/agents",
            headers=auth,
            json={
                "name": "T1",
                "description": "Books synthetic clinic appointments",
                "phone_number": phone,
                "simulated_agent_bug": contradicted,
            },
        )
    ).json()
    await client.post(
        f"/agents/{agent['id']}/authorise", headers=auth, json={"kind": "owned", "attested": True}
    )
    generated = await client.post(
        f"/agents/{agent['id']}/gauntlets:generate", headers=auth, json={}
    )
    assert generated.status_code == 201, generated.text
    await work()
    gauntlet = (await client.get(f"/gauntlets/{generated.json()['id']}", headers=auth)).json()
    assert generated.json()["generation_status"] == "queued"
    assert gauntlet["generation_status"] == "ready"
    assert len(gauntlet["scenarios"]) == 5
    scenario = gauntlet["scenarios"][1]
    response = await client.patch(
        f"/scenarios/{scenario['id']}",
        headers=auth,
        json={"identity": {"name": "No Answer Example", "backstory": "Synthetic caller."}},
    )
    assert response.status_code == 200, response.text
    relay = SimulatedTelephony._relay

    async def simulate_no_answer(self, call, sid):
        if call.identity_name != "No Answer Example":
            return await relay(self, call, sid)
        await self.callback(call, sid, "initiated")
        await self.callback(call, sid, "ringing")
        await self.callback(call, sid, "no-answer")

    monkeypatch.setattr(SimulatedTelephony, "_relay", simulate_no_answer)
    queued = await client.post(
        "/runs",
        headers=auth,
        json={
            "agent_version_id": agent["latest_version"]["id"],
            "gauntlet_id": gauntlet["id"],
            "scenario_ids": [row["id"] for row in gauntlet["scenarios"][:3]],
            "max_call_duration_ms": 30_000,
            "budget_cents": 100,
            "confirm": True,
        },
    )
    assert queued.status_code == 200, queued.text
    async with sessions() as session:
        workspace_id = await session.scalar(
            select(Workspace.id).where(Workspace.clerk_org_id == "org_alpha")
        )
    call_id = queued.json()["calls"][0]["id"]
    neighbor_prefix = f"{settings.redis_key_prefix}neighbor:"
    neighbor_queue = f"{neighbor_prefix}heckle:dial"
    redis = app.state.redis
    assert await reserve(
        redis,
        workspace_id,
        phone,
        call_id,
        cps=1,
        workspace_limit=1,
        target_limit=1,
        lease_seconds=60,
        prefix=neighbor_prefix,
    )
    await enqueue(redis, "dial", workspace_id, call_id, queue=neighbor_queue)
    neighbor_job = job_key("dial", workspace_id, call_id, queue=neighbor_queue)
    assert await redis.zscore(neighbor_queue, neighbor_job) is not None
    readiness = (await client.get("/health/ready")).json()
    assert readiness["queue_depth"] == 3
    path = f"/runs/{queued.json()['id']}"
    sse = asyncio.create_task(client.get(f"{path}/events", headers=auth))
    try:
        await work()
        assert await redis.zscore(neighbor_queue, neighbor_job) is not None
        report = (await client.get(path, headers=auth)).json()
        assert report["status"] == "done"
        assert report["number"] == 1
        observed = []
        for call in report["calls"]:
            evidence = (await client.get(f"/calls/{call['id']}", headers=auth)).json()
            observed.extend(c for c in evidence["claims"] if c["outcome"] == "contradicted")
            for claim in evidence["claims"]:
                quote = next(
                    q for q in claim["receipt"]["evidence"] if q["turn_id"] == claim["turn_id"]
                )
                assert claim["text"] == quote["quote"]
                assert claim["summary"]
            assert evidence["actual_cost_cents"] == 0
        assert bool(observed) is contradicted
        assert all(c["receipt"]["validated"] for c in observed)
        findings = (await client.get("/findings", headers=auth)).json()["items"]
        assert bool(findings) is contradicted
        if findings:
            assert findings[0]["category"] == "false_confirmation"
            updated = await client.patch(
                f"/findings/{findings[0]['id']}",
                headers=auth,
                json={"status": "confirmed"},
            )
            assert updated.json()["status"] == "confirmed"
        async with sessions() as session:
            workspace_id = await session.scalar(
                select(Workspace.id).where(Workspace.clerk_org_id == "org_alpha")
            )
            stored = await session.scalars(
                select(CallEvent.type).where(
                    CallEvent.workspace_id == workspace_id,
                    CallEvent.call_id.in_([row["id"] for row in report["calls"]]),
                )
            )
            event_types = set(stored)
            assert {"setup", "turn", "truth_change", "end"} <= event_types
            assert "twilio.status.no-answer" in event_types
        frames = [
            json.loads(line[6:])
            for line in (await asyncio.wait_for(sse, 5)).text.splitlines()
            if line.startswith("data: ")
        ]
        assert frames[-1]["type"] == "run.done"
        for call in report["calls"]:
            status = [
                f["status"]
                for f in frames
                if f["type"] == "call.status" and f["call_id"] == call["id"]
            ]
            if call["status"] == "no_answer":
                assert status[-2:] == ["dialing", "no_answer"]
                assert call["verdict"] is None
            else:
                assert status[-4:] == ["dialing", "in_call", "judging", "done"]
        progress = [f["completed_calls"] for f in frames if f["type"] == "run.progress"]
        assert progress == sorted(progress) and progress[-1] == 3
        assert sum(call["status"] == "no_answer" for call in report["calls"]) == 1
        response = await client.post(f"{path}/report-card", headers=auth, json={})
        assert response.json()["pass_rate"] == (0.0 if contradicted else 1.0)
    finally:
        if not sse.done():
            sse.cancel()

    if contradicted:
        active = peak = 0
        started = asyncio.Event()
        release = asyncio.Event()
        original = SimulatedTelephony._relay

        async def staggered(self, call, sid):
            nonlocal active, peak
            active += 1
            peak = max(peak, active)
            if active == 3:
                started.set()
            try:
                await release.wait()
                return await original(self, call, sid)
            finally:
                active -= 1

        monkeypatch.setattr(SimulatedTelephony, "_relay", staggered)
        queued = await client.post(
            "/runs",
            headers=auth,
            json={
                "agent_version_id": agent["latest_version"]["id"],
                "gauntlet_id": gauntlet["id"],
                "max_call_duration_ms": 30_000,
                "budget_cents": 100,
                "confirm": True,
            },
        )
        assert queued.status_code == 200 and len(queued.json()["calls"]) == 5
        assert queued.json()["number"] == 2
        fast_dial = settings.model_copy(update={"global_calls_per_second": 100})
        processing = asyncio.create_task(work(fast_dial))
        try:
            await asyncio.wait_for(started.wait(), timeout=5)
            # The other two dial jobs have time to contend for the same number.
            await asyncio.sleep(0.35)
            queued_path = f"/runs/{queued.json()['id']}"
            current = (await client.get(queued_path, headers=auth)).json()
            assert sum(call["status"] == "queued" for call in current["calls"]) == 2
        finally:
            release.set()
            await asyncio.wait_for(processing, timeout=10)
        assert peak == 3
        assert (await client.get(queued_path, headers=auth)).json()["status"] == "done"
