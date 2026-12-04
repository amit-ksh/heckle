import asyncio
import json
import sys
from datetime import UTC, datetime
from secrets import randbelow, token_hex

import pytest
from arq.worker import Worker
from sqlalchemy import select
from test_api import api as api
from test_api import run_analysis_worker
from test_b8 import demo_api as demo_api
from test_data_model import isolated_db as isolated_db
from test_data_model import sessions as sessions

from heckle.api.fixtures import fixture_id
from heckle.api.public import public_digest
from heckle.domain import models as m
from heckle.domain.repo import WorkspaceScopedRepository
from heckle.judge.analysis import Citation, ClaimChecks
from heckle.telephony.simulated import BookingRelay, SimulatedTelephony
from heckle.tools.relay_simulator import ScriptedJudge
from heckle.workers.worker import worker_options


async def run_dial_worker(client, sessions):
    app = client._transport.app
    worker = Worker(
        **worker_options(app.state.settings, sessions, queue_name=app.state.queue_name),
        burst=True,
        poll_delay=0.01,
        handle_signals=sys.platform == "win32",
    )
    try:
        await worker.async_run()
        assert worker.jobs_failed == 0
    finally:
        await worker.close()


@pytest.fixture
async def public_api(api):
    client, headers, _, settings = api
    ip = f"2001:db8::{token_hex(2)}:{token_hex(2)}"
    client._transport.client = (ip, 1234)

    # Simulated calls never contact these numbers.
    phone = f"+1415{randbelow(7000000) + 2000000:07d}"
    yield client, headers, settings, phone

    redis = client._transport.app.state.redis
    day = datetime.now(UTC).date().isoformat()
    await redis.delete(*(f"heckle:public:{day}:{public_digest(value)}" for value in (phone, ip)))


async def test_lock_finding_sets_status_and_links_locked_test(demo_api, sessions):
    client, headers, _, workspace_id = demo_api
    auth = headers()
    seeded = (await client.get("/findings", headers=auth)).json()["items"][0]
    assert seeded["status"] == "locked"
    assert seeded["locked_test_id"]
    async with sessions.begin() as session:
        repo = WorkspaceScopedRepository(session, workspace_id, m.Finding)
        source = await repo.get(seeded["id"])
        row = await repo.add(
            call_id=source.call_id,
            claim_id=source.claim_id,
            category=source.category,
            severity=source.severity,
            likely_cause=source.likely_cause,
        )
        new_finding = row.id
    path = f"/findings/{new_finding}/lock"
    before = (await client.get("/findings", headers=auth)).json()["items"]
    assert next(row for row in before if row["id"] == new_finding)["locked_test_id"] is None
    locked, retried = await asyncio.gather(
        client.post(path, headers=auth), client.post(path, headers=auth)
    )
    assert locked.status_code == retried.status_code == 201
    assert locked.json()["id"] == retried.json()["id"]
    after = (await client.get("/findings", headers=auth)).json()["items"]
    finding = next(row for row in after if row["id"] == new_finding)
    assert (finding["status"], finding["locked_test_id"]) == ("locked", locked.json()["id"])
    assert (await client.post(path, headers=headers(org="org_beta"))).status_code == 404


@pytest.mark.parametrize(
    "provider_status", ["no-answer", "busy", "failed", "timed_out", "interrupted_by_infra"]
)
async def test_verification_connection_failure_has_no_regression(
    demo_api, sessions, monkeypatch, provider_status
):
    client, headers, agent, _ = demo_api
    auth = headers()
    await client.post(
        f"/agents/{agent['id']}/authorise", headers=auth, json={"kind": "owned", "attested": True}
    )
    locked = (await client.get("/locked-tests", headers=auth)).json()["items"][0]
    newer = await client.post(f"/agents/{agent['id']}/versions", headers=auth, json={})
    assert newer.status_code == 201, newer.text
    submitted = await client.post(
        f"/locked-tests/{locked['id']}/verify",
        headers=auth,
        json={"agent_version_id": newer.json()["id"], "budget_cents": 100},
    )
    assert submitted.status_code == 202, submitted.text
    assert submitted.json()["outcome"] is None

    async def cannot_connect(self, call, sid):
        await self.callback(call, sid, provider_status)

    monkeypatch.setattr(SimulatedTelephony, "_relay", cannot_connect)
    await run_dial_worker(client, sessions)
    result = await client.get(f"/verifications/{submitted.json()['id']}", headers=auth)
    assert result.json()["outcome"] == "connection_failed"
    assert result.json()["after"]["receipt"] is None
    call = (await client.get(f"/calls/{result.json()['after']['call_id']}", headers=auth)).json()
    assert call["verdict"] is None
    assert (await client.get(f"/runs/{call['run_id']}", headers=auth)).json()["pass_rate"] is None
    assert (await client.get("/workspace/stats", headers=auth)).json()["fixes_verified"] == 1


async def test_public_request_accepts_description_and_defaults_to_mind_changer(
    public_api, sessions
):
    client, _, _, phone = public_api
    path = "/public/heckle-me"
    body = {"phone_number": phone, "agent_description": "Books appointments"}
    for invalid in (
        body | {"agent_description": "x" * 201},
        body | {"phone_number": "911"},
        body | {"phone_number": "+19005551234"},
    ):
        assert (await client.post(path, json=invalid)).status_code == 422
    response = await client.post(path, json=body)
    assert response.status_code == 202, response.text
    async with sessions() as session:
        result = await session.execute(
            select(m.Call, m.AgentVersion.description)
            .join(m.Run, (m.Run.id == m.Call.run_id) & (m.Run.workspace_id == m.Call.workspace_id))
            .join(
                m.AgentVersion,
                (m.AgentVersion.id == m.Run.agent_version_id)
                & (m.AgentVersion.workspace_id == m.Run.workspace_id),
            )
            .where(m.Call.workspace_id == m.PUBLIC_WORKSPACE_ID, m.Call.id == response.json()["id"])
        )
        call, description = result.one()
        assert call.scenario_snapshot["heckler_name"] == "The Mind-Changer"
        assert description == body["agent_description"]


async def test_public_status_and_claim_follow_simulated_call(public_api, sessions, monkeypatch):
    client, headers, _, phone = public_api
    submitted = await client.post("/public/heckle-me", json={"phone_number": phone})
    assert submitted.status_code == 202, submitted.text
    call_id = submitted.json()["id"]
    path = f"/public/heckles/{call_id}"
    claim_path = f"{path}/claim"

    async def poll(status):
        response = await client.get(path)
        assert response.status_code == 200, response.text
        result = response.json()
        assert result["status"] == status
        if status != "done":
            assert result["teaser"] is None and result["signup_token"] is None
        return result

    assert (await client.get(f"/public/heckles/{fixture_id('call', 1)}")).status_code == 404
    await poll("queued")
    dialling, heckling = asyncio.Event(), asyncio.Event()
    answer, finish = asyncio.Event(), asyncio.Event()
    relay, receive_json = SimulatedTelephony._relay, BookingRelay.receive_json

    async def start_relay(self, call, sid):
        dialling.set()
        await answer.wait()
        await relay(self, call, sid)

    async def continue_relay(self):
        heckling.set()
        await finish.wait()
        return await receive_json(self)

    monkeypatch.setattr(SimulatedTelephony, "_relay", start_relay)
    monkeypatch.setattr(BookingRelay, "receive_json", continue_relay)
    worker = asyncio.create_task(run_dial_worker(client, sessions))
    try:
        await asyncio.wait_for(dialling.wait(), 5)
        await poll("dialling")
        answer.set()
        await asyncio.wait_for(heckling.wait(), 5)
        await poll("heckling")
    finally:
        answer.set()
        finish.set()
        await asyncio.wait_for(worker, 10)
    await poll("judging")

    original_structured = ScriptedJudge.structured

    async def judge_with_supporting_quotes(self, prompt, schema, **kwargs):
        result = await original_structured(self, prompt, schema, **kwargs)
        if schema is ClaimChecks:
            supporting = [
                Citation(turn_id=turn["id"], quote=turn["text"], at_ms=turn["start_ms"])
                for turn in json.loads(prompt)["turns"]
                if turn["speaker"] == "heckler"
            ][:3]
            for check in result.checks:
                check.evidence = supporting
        return result

    monkeypatch.setattr(ScriptedJudge, "structured", judge_with_supporting_quotes)
    await run_analysis_worker(client, sessions)
    done = await poll("done")
    assert done["teaser"]["validated"]
    assert len(done["teaser"]["evidence"]) == 3
    proof = {"signup_token": done["signup_token"]}
    assert (await client.post(claim_path, json=proof)).status_code == 401
    invalid = await client.post(claim_path, json={"signup_token": "invalid"}, headers=headers())
    assert invalid.status_code == 404
    claimed = await client.post(claim_path, json=proof, headers=headers())
    assert claimed.status_code == 200, claimed.text
    report = claimed.json()
    assert report["visibility"] == "private" and report["share_url"] is None
    receipt = next(row for row in report["receipts"] if row["id"] == done["teaser"]["id"])
    assert len(receipt["evidence"]) > 3
    assert done["teaser"]["evidence"] == receipt["evidence"][:3]
    assert (await client.post(claim_path, json=proof, headers=headers())).json() == report
    assert (
        await client.post(claim_path, json=proof, headers=headers(org="org_beta"))
    ).status_code == 404


async def test_public_status_failed_when_call_does_not_connect(public_api, sessions, monkeypatch):
    client, _, _, phone = public_api
    submitted = await client.post("/public/heckle-me", json={"phone_number": phone})
    assert submitted.status_code == 202, submitted.text
    id = submitted.json()["id"]

    async def no_answer(self, call, sid):
        await self.callback(call, sid, "no-answer")

    monkeypatch.setattr(SimulatedTelephony, "_relay", no_answer)
    await run_dial_worker(client, sessions)
    response = await client.get(f"/public/heckles/{id}")
    assert response.status_code == 200, response.text
    assert response.json() == {"id": id, "status": "failed", "teaser": None, "signup_token": None}


async def test_public_report_card_includes_gauntlet_hecklers_and_evidence_speakers(demo_api):
    client, headers, agent, _ = demo_api
    auth = headers()
    gauntlets = (await client.get(f"/gauntlets?agent_id={agent['id']}", headers=auth)).json()[
        "items"
    ]
    gauntlet = next(row for row in gauntlets if row["name"] == "Booking basics")
    runs = (await client.get("/runs", headers=auth)).json()["items"]
    run = next(run for run in runs if run["gauntlet_id"] == gauntlet["id"])
    created = await client.post(
        f"/runs/{run['id']}/report-card", headers=auth, json={"visibility": "public"}
    )
    report = (await client.get(created.json()["share_url"])).json()
    assert report["gauntlet_name"] == gauntlet["name"]
    assert {row["id"] for row in report["hecklers_used"]} == {
        row["heckler_id"] for row in gauntlet["scenarios"]
    }
    assert {row["name"] for row in report["hecklers_used"]} == {
        call["heckler_name"]
        for call in (await client.get(f"/runs/{run['id']}", headers=auth)).json()["calls"]
    }
    assert {row["speaker"] for row in report["receipts"][0]["evidence"]} == {"agent", "heckler"}


async def test_public_rate_limit_matches_openapi_and_retry_after_header(public_api):
    client, _, _, phone = public_api
    path = "/public/heckle-me"
    payload = {"phone_number": phone}
    first = await client.post(path, json=payload)
    assert first.status_code == 202
    blocked = await client.post(path, json=payload)
    assert blocked.status_code == 429
    error = blocked.json()["error"]
    assert error["code"] == "rate_limited"
    delay = error["details"]["retry_after_seconds"]
    assert type(delay) is int and 0 < delay <= 86_400
    assert blocked.headers["Retry-After"] == str(delay)
    schema = (await client.get("/openapi.json")).json()
    response = schema["paths"][path]["post"]["responses"]["429"]
    assert "Retry-After" in response["headers"]
    spec = response["content"]["application/json"]["schema"]
    models = schema["components"]["schemas"]
    for field in ("error", "details", "retry_after_seconds"):
        if "$ref" in spec:
            spec = models[spec["$ref"].split("/")[-1]]
        assert field in spec["required"]
        if field == "details":
            assert spec["properties"]["code"]["const"] == "rate_limited"
        spec = spec["properties"][field]
    assert spec["type"] == "integer"


async def test_live_public_intake_requires_phone_bound_single_use_proof(public_api):
    client, _, settings, phone = public_api
    settings.telephony_mode = "twilio"
    redis = client._transport.app.state.redis
    token = token_hex(16)
    key = f"heckle:verified-phone:{public_digest(token)}"
    path = "/public/heckle-me"
    body = {"phone_number": phone, "heckler_id": fixture_id("hkl", 1)}
    assert (await client.post(path, json=body)).status_code == 403
    await redis.set(key, "+14155550142", ex=60)
    try:
        verified = body | {"verification_token": token}
        invalid = await client.post(path, json=verified)
        assert invalid.status_code == 403
        assert invalid.json()["error"]["code"] == "not_authorised_number"
        await redis.set(key, phone, ex=60)
        accepted = await client.post(path, json=verified)
        assert accepted.status_code == 202, accepted.text
        assert (await client.post(path, json=verified)).status_code == 403
    finally:
        await redis.delete(key)
