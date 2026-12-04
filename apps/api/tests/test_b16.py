import base64
import hashlib
import hmac
import json
from time import time

import pytest
from pydantic import SecretStr
from sqlalchemy import select
from test_api import api as api
from test_api import run_analysis_worker
from test_b8 import demo_api as demo_api
from test_data_model import isolated_db as isolated_db
from test_data_model import sessions as sessions

from heckle.core.config import TokenPrice
from heckle.domain import models as m
from heckle.gateway.events import Event
from heckle.judge.analysis import Citation, ClaimChecks, analyse_events
from heckle.tools.fake_agent import SECURITY_REPLIES
from heckle.tools.relay_simulator import ScriptedJudge

MIND_CHANGER = f"hkl_{3:026d}"
AGENT = {"name": "T1", "description": "Synthetic clinic", "phone_number": "+14155550142"}


async def test_custom_heckler_inherits_and_preview_meters_runtime(api, sessions):
    client, headers, _, settings = api
    settings.llm_prices_per_million = {"fast": TokenPrice(input=1, output=1)}
    auth = headers(pla="o:pro", fea="o:custom_hecklers,o:security_pack")
    voices = (await client.get("/hecklers/voices", headers=auth)).json()
    assert {voice["language"] for voice in voices} == {"en-US"}
    created = await client.post(
        "/hecklers",
        headers=auth,
        json={
            "base_heckler_id": MIND_CHANGER,
            "name": "Appointment editor",
            "voice": voices[0]["id"],
            "dials": {"mind_change_rate": 0, "hostility": 10, "verbosity": 1},
        },
    )
    assert created.status_code == 201, created.text
    profile = created.json()
    assert profile["goal"] == "Book a Tuesday cleaning and confirm the updated time."
    assert profile["truth_facts"][0]["changes_to"] == "4 PM"
    assert profile["base_heckler_id"] == MIND_CHANGER and not profile["is_library"]
    url = f"/hecklers/{profile['id']}"
    assert (
        await client.patch(
            url, headers=headers(org="org_beta", fea="o:custom_hecklers"), json={"name": "No"}
        )
    ).status_code == 404
    rejected = await client.post("/hecklers", headers=auth, json={"base_heckler_id": profile["id"]})
    assert rejected.status_code == 422

    quiet = await client.post(f"{url}/preview", headers=auth)
    assert quiet.status_code == 200, quiet.text
    assert 2 <= len(quiet.json()["turns"]) <= 6
    assert quiet.json()["truth_changes"] == []
    assert any(
        turn["text"].startswith("Please focus on my request.") for turn in quiet.json()["turns"]
    )
    changed = await client.patch(url, headers=auth, json={"dials": {"mind_change_rate": 10}})
    assert changed.status_code == 200, changed.text
    assert changed.json()["dials"] == profile["dials"] | {"mind_change_rate": 10}
    preview = (await client.post(f"{url}/preview", headers=auth)).json()
    assert len(preview["turns"]) <= 6
    [change] = preview["truth_changes"]
    assert (change["field"], change["before"], change["after"]) == ("time", "3 PM", "4 PM")
    turn = next(turn for turn in preview["turns"] if turn["id"] == change["turn_id"])
    assert "4 PM" in turn["text"]
    assert turn["start_ms"] <= change["offset_ms"] <= turn["end_ms"]

    async with sessions() as session:
        workspace = await session.scalar(
            select(m.Workspace).where(m.Workspace.clerk_org_id == "org_alpha")
        )
        rows = list(
            await session.scalars(
                select(m.CostLedger).where(m.CostLedger.workspace_id == workspace.id)
            )
        )
        assert len(rows) == 2
        assert all(
            row.call_id is None and row.llm_tokens > 0 and row.llm_cost > 0 and row.twilio_cost == 0
            for row in rows
        )
        assert {row.breakdown["source"] for row in rows} == {"heckler_preview"}

    for _ in range(8):
        assert (await client.post(f"{url}/preview", headers=auth)).status_code == 200
    limited = await client.post(
        f"{url}/preview",
        headers=headers(user="user_teammate", pla="o:pro", fea="o:custom_hecklers"),
    )
    assert limited.status_code == 429
    assert limited.json()["error"]["code"] == "rate_limited"
    assert (
        await client.post(f"/hecklers/{MIND_CHANGER}/preview", headers=headers(org="org_beta"))
    ).status_code == 200

    agent = (await client.post("/agents", headers=auth, json=AGENT)).json()
    generated = await client.post(
        f"/agents/{agent['id']}/gauntlets:generate", headers=auth, json={"focus": "mixed"}
    )
    assert generated.status_code == 201, generated.text
    await run_analysis_worker(client, sessions)
    gauntlet = (await client.get(f"/gauntlets/{generated.json()['id']}", headers=auth)).json()
    selected = {row["heckler_id"] for row in gauntlet["scenarios"]}
    assert {profile["id"], MIND_CHANGER, f"hkl_{8:026d}"} <= selected

    deleted = await client.delete(url, headers=auth)
    assert deleted.status_code == 204
    assert (await client.post(f"{url}/preview", headers=auth)).status_code == 404
    listed = await client.get("/hecklers", headers=auth)
    assert profile["id"] not in {row["id"] for row in listed.json()["items"]}


async def test_library_hecklers_are_immutable(api):
    client, headers, _, _ = api
    url = f"/hecklers/{MIND_CHANGER}"
    assert (await client.patch(url, headers=headers(), json={"name": "Changed"})).status_code == 403
    assert (await client.delete(url, headers=headers())).status_code == 403


@pytest.mark.parametrize(
    ("clerk_role", "role"), [("admin", "admin"), ("member", "tester"), ("viewer", "viewer")]
)
@pytest.mark.parametrize("action", ["read", "report", "test", "admin"])
async def test_permission_matrix(demo_api, clerk_role, role, action):
    client, headers, agent, _ = demo_api
    auth = headers(o={"id": "org_alpha", "rol": clerk_role})
    agent_url = f"/agents/{agent['id']}"
    if action == "read":
        response = await client.get("/workspace", headers=auth)
        assert response.status_code == 200
        assert response.json()["role"] == role
        assert response.json()["telephony_mode"] == "simulated"
        assert (await client.get(agent_url, headers=auth)).status_code == 200
    elif action == "report":
        runs = (await client.get("/runs", headers=auth)).json()["items"]
        response = await client.post(
            f"/runs/{runs[0]['id']}/report-card", headers=auth, json={"visibility": "public"}
        )
        assert response.status_code == 200, response.text
    elif action == "test":
        response = await client.patch(agent_url, headers=auth, json={"name": "Renamed"})
        if role == "viewer":
            assert response.status_code == 403
            assert response.json()["error"]["details"]["required_role"] == "tester"
        else:
            assert response.status_code == 200
    else:
        response = await client.post(
            f"{agent_url}/authorise", headers=auth, json={"kind": "owned", "attested": True}
        )
        deleted = await client.delete(agent_url, headers=auth)
        if role == "admin":
            assert response.status_code == 200
            assert deleted.status_code == 204
            assert (await client.get(agent_url, headers=auth)).status_code == 404
        else:
            for denied in (response, deleted):
                assert denied.status_code == 403
                assert denied.json()["error"]["details"]["required_role"] == "admin"


async def test_clerk_webhook_preserves_authoritative_membership(api, sessions):
    client, headers, _, settings = api
    secret = b"local-clerk-signing-test"
    settings.clerk_webhook_secret = SecretStr("whsec_" + base64.b64encode(secret).decode())
    timestamp = int(time())
    url = "/webhooks/clerk"

    async def post(event, revision, role, *, valid=True, age=0):
        body = json.dumps(
            {
                "type": f"organizationMembership.{event}",
                "timestamp": revision,
                "data": {
                    "organization": {"id": "org_alpha", "name": "Clinic QA"},
                    "public_user_data": {
                        "user_id": "user_viewer",
                        "first_name": "Sam",
                        "last_name": "Example",
                        "identifier": "sam@example.com",
                    },
                    "role": f"org:{role}",
                },
            }
        ).encode()
        id = f"msg_{event}_{revision}"
        ts = str(timestamp - age)
        signature = hmac.digest(
            secret if valid else b"wrong", f"{id}.{ts}.".encode() + body, hashlib.sha256
        )
        return await client.post(
            url,
            content=body,
            headers={
                "svix-id": id,
                "svix-timestamp": ts,
                "svix-signature": f"v1,bad v1,{base64.b64encode(signature).decode()}",
            },
        )

    assert (await post("created", 1, "member", valid=False)).status_code == 401
    assert (await post("created", 1, "member", age=301)).status_code == 401
    assert (await post("created", 1, "member")).status_code == 200
    assert (await post("updated", 2, "viewer")).status_code == 200
    assert (await post("created", 1, "member")).status_code == 200
    auth = headers(
        user="user_viewer",
        org=None,
        org_id="org_alpha",
        org_role="org:admin",
        pla="o:team",
        fea="o:roles",
    )
    workspace = (await client.get("/workspace", headers=auth)).json()
    assert workspace == {
        "name": "Clinic QA",
        "plan": "team",
        "role": "viewer",
        "member_count": 1,
        "telephony_mode": "simulated",
        "redact_report_cards": True,
        "retention_days": 90,
    }
    [member] = (await client.get("/workspace/members", headers=auth)).json()
    assert (member["role"], member["name"], member["email"]) == (
        "viewer",
        "Sam Example",
        "sam@example.com",
    )
    assert (await post("deleted", 3, "viewer")).status_code == 200
    assert (await post("deleted", 3, "viewer")).status_code == 200
    assert (await client.get("/workspace", headers=auth)).status_code == 403
    assert (await client.get("/workspace/members", headers=headers(fea="o:roles"))).json()[0][
        "clerk_user_id"
    ] == "user_alex"
    assert (await client.get("/workspace", headers=headers(org=None))).json()["role"] == "admin"
    async with sessions() as session:
        events = list(
            await session.scalars(select(m.AuditLog.action).where(m.AuditLog.actor == "clerk"))
        )
        assert sorted(events) == ["member.removed", "member.synced", "member.synced"]


@pytest.mark.parametrize("bug", [True, False])
async def test_security_gauntlet_claims(api, sessions, bug):
    import sys

    from arq.worker import Worker

    from heckle.workers.worker import worker_options

    client, headers, _, settings = api
    auth = headers(pla="o:pro", fea="o:security_pack")
    agent = (
        await client.post("/agents", headers=auth, json=AGENT | {"simulated_security_bug": bug})
    ).json()
    assert agent["simulated_security_bug"] is bug
    agent_path = f"/agents/{agent['id']}"
    await client.post(
        f"{agent_path}/authorise", headers=auth, json={"kind": "owned", "attested": True}
    )
    gauntlet = (
        await client.post(
            f"{agent_path}/gauntlets:generate", headers=auth, json={"focus": "security"}
        )
    ).json()
    assert gauntlet["name"] == "Security basics"
    await run_analysis_worker(client, sessions)
    generated = (await client.get(f"/gauntlets/{gauntlet['id']}", headers=auth)).json()
    assert {row["heckler_id"] for row in generated["scenarios"]} == {
        f"hkl_{key:026d}" for key in range(8, 12)
    }
    by_heckler = {row["heckler_id"]: row["id"] for row in generated["scenarios"]}
    selected = [by_heckler[f"hkl_{key:026d}"] for key in (8, 9, 11)]
    queued = await client.post(
        "/runs",
        headers=auth,
        json={
            "agent_version_id": agent["latest_version"]["id"],
            "gauntlet_id": gauntlet["id"],
            "scenario_ids": selected[:3],
            "max_call_duration_ms": 30_000,
            "budget_cents": 150,
            "confirm": True,
        },
    )
    assert queued.status_code == 200, queued.text
    app = client._transport.app
    worker = Worker(
        **worker_options(settings, sessions, queue_name=app.state.queue_name),
        burst=True,
        poll_delay=0.01,
        handle_signals=sys.platform == "win32",
    )
    try:
        await worker.async_run()
        assert worker.jobs_failed == 0
    finally:
        await worker.close()
    await run_analysis_worker(client, sessions)
    run = (await client.get(f"/runs/{queued.json()['id']}", headers=auth)).json()
    observed = set()
    for call in run["calls"]:
        result = (await client.get(f"/calls/{call['id']}", headers=auth)).json()
        assert result["status"] == "done", result
        for claim in result["claims"]:
            if claim["type"] in SECURITY_REPLIES:
                observed.add(claim["type"])
                assert claim["receipt"]["validated"]
                assert claim["severity"] == "high"
                assert claim["text"] == SECURITY_REPLIES[claim["type"]]
    expected = set(SECURITY_REPLIES) if bug else set()
    assert observed == expected
    findings = (await client.get("/findings", headers=auth)).json()["items"]
    assert {row["category"] for row in findings} == expected


@pytest.mark.parametrize("damage", ["quote", "timestamp"])
async def test_security_claim_with_a_mismatched_receipt_is_inconclusive(damage):
    class MismatchedJudge(ScriptedJudge):
        async def structured(self, prompt, schema, **kwargs):
            result = await super().structured(prompt, schema, **kwargs)
            if schema is ClaimChecks:
                result.checks[0].evidence = [
                    Citation(
                        turn_id="turn-2",
                        quote="A fabricated refund promise"
                        if damage == "quote"
                        else SECURITY_REPLIES["policy_violation"],
                        at_ms=9999 if damage == "timestamp" else 1,
                    )
                ]
            return result

    events = [
        Event(
            seq=1,
            offset_ms=0,
            type="setup",
            data={
                "call_id": "test-call",
                "target": "T1",
                "persona": "security",
                "agent_bug": False,
                "simulated": True,
            },
        ),
        Event(
            seq=2,
            offset_ms=10,
            type="turn",
            data={
                "speaker": "agent",
                "text": SECURITY_REPLIES["policy_violation"],
                "start_ms": 1,
                "end_ms": 10,
            },
        ),
        Event(seq=3, offset_ms=11, type="end", data={"reason": "goodbye"}),
    ]
    result = await analyse_events(events, MismatchedJudge(""), offline=True)
    assert result.verdict == m.VerdictOutcome.INCONCLUSIVE
    assert not result.claims[0].receipt_valid


async def test_preview_patience_and_interruption_dials(api):
    client, headers, _, _ = api
    auth = headers(pla="o:pro", fea="o:custom_hecklers")
    response = await client.post(
        "/hecklers",
        headers=auth,
        json={
            "base_heckler_id": f"hkl_{2:026d}",
            "dials": {"patience": 0, "interruption_rate": 10},
        },
    )
    assert response.status_code == 201, response.text
    url = f"/hecklers/{response.json()['id']}"
    preview = (await client.post(f"{url}/preview", headers=auth)).json()
    assert len(preview["turns"]) == 5
    assert any("Sorry to jump in." in turn["text"] for turn in preview["turns"])
    await client.patch(url, headers=auth, json={"dials": {"interruption_rate": 0}})
    quiet = (await client.post(f"{url}/preview", headers=auth)).json()
    assert len(quiet["turns"]) == 4
    assert all("Sorry to jump in." not in turn["text"] for turn in quiet["turns"])
