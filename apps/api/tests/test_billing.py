import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import SecretStr
from sqlalchemy import select
from test_api import api as api
from test_b18 import create_key
from test_data_model import isolated_db as isolated_db
from test_data_model import sessions as sessions
from twilio.request_validator import RequestValidator

from heckle.domain import models as m
from heckle.domain.credits import calendar_month


async def test_workspace_plan_gates_features(api):
    client, headers, requests, _ = api
    path = "/workspace/usage"
    fallback = (await client.get(path, headers=headers())).json()
    assert fallback == {
        "plan": "free",
        "credits_granted": 30,
        "credits_used": 0,
        "credits_remaining": 30,
        "reset_at": calendar_month(datetime.now(UTC))[1].isoformat().replace("+00:00", "Z"),
        "spend_per_day": [],
    }
    assert (await client.get("/workspace/members", headers=headers())).status_code == 403
    assert (
        await client.get("/workspace/members", headers=headers(pla="o:team", fea="o:roles"))
    ).status_code == 200
    body = {"name": "Example", "base_heckler_id": f"hkl_{3:026d}"}
    denied = await client.post("/hecklers", headers=headers(pla="o:pro", fea="o:"), json=body)
    assert denied.status_code == 403
    assert denied.json()["error"]["details"] == {
        "feature": "custom_hecklers",
        "required_plan": "pro",
        "upgrade_url": "/pricing",
    }
    member = headers(pla="o:pro", fea="o:custom_hecklers", o={"id": "org_alpha", "rol": "viewer"})
    denied = await client.post("/hecklers", headers=member, json=body)
    assert denied.json()["error"]["details"] == {"required_role": "tester"}
    assert len(requests) == 1


@pytest.mark.parametrize("org", [None, "org_alpha"])
async def test_default_plan_applies_to_workspaces_that_never_had_one(api, sessions, org):
    client, headers, _, settings = api
    settings.billing_default_plan = "team"
    settings.api_key_pepper = SecretStr("local-ci-pepper")
    auth = headers(org=org)

    response = await client.get("/workspace", headers=auth)
    assert response.status_code == 200, response.text
    assert response.json()["plan"] == "team"
    assert response.json()["retention_days"] == settings.retention_team_days
    assert (await client.get("/workspace/members", headers=auth)).status_code == 200
    _, bearer = await create_key(client, auth)
    assert (await client.get("/workspace", headers=bearer)).json()["plan"] == "team"
    assert (await client.get(f"/ci/checks/ci_{'0' * 26}", headers=bearer)).status_code == 404
    async with sessions() as session:
        workspace = await session.scalar(select(m.Workspace))
        assert workspace.billing_features is None
        assert workspace.billing_observed_at is None


async def test_stored_plan_overrides_the_default_and_expires(api, sessions):
    client, headers, _, settings = api
    settings.billing_default_plan = "team"
    assert (await client.get("/workspace", headers=headers())).json()["plan"] == "team"
    async with sessions.begin() as session:
        workspace = await session.scalar(select(m.Workspace))
        workspace.plan, workspace.billing_features = "pro", ["custom_hecklers"]
    assert (await client.get("/workspace", headers=headers())).json()["plan"] == "pro"
    assert (await client.get("/workspace/members", headers=headers())).status_code == 403
    async with sessions.begin() as session:
        workspace = await session.scalar(select(m.Workspace))
        workspace.billing_expires_at = datetime.now(UTC) - timedelta(seconds=1)
    assert (await client.get("/workspace", headers=headers())).json()["plan"] == "free"


async def test_set_plan_tool_upgrades_a_workspace_and_audits_it(api, sessions):
    from heckle.tools.set_plan import main as set_plan_main
    from heckle.tools.set_plan import set_plan

    client, headers, _, _ = api
    assert (await client.get("/workspace", headers=headers())).json()["plan"] == "free"
    async with sessions.begin() as session:
        workspace = await session.scalar(select(m.Workspace))
        workspace_id = workspace.id
        await set_plan(session, workspace_id, "team")
    workspace = (await client.get("/workspace", headers=headers())).json()
    assert workspace["plan"] == "team"
    assert (await client.get("/workspace/members", headers=headers())).status_code == 200
    usage = (await client.get("/workspace/usage", headers=headers())).json()
    assert usage["credits_granted"] == 1000
    async with sessions() as session:
        row = await session.scalar(select(m.Workspace))
        assert (row.billing_source, row.billing_expires_at) == ("operator", None)
        audit = await session.scalar(
            select(m.AuditLog).where(m.AuditLog.action == "workspace.plan_set")
        )
        assert audit.actor == "operator" and audit.details == {
            "previous_plan": "free",
            "plan": "team",
        }
    with pytest.raises(LookupError):
        async with sessions.begin() as session:
            await set_plan(session, "wsp_" + "0" * 26, "pro")
    with pytest.raises(SystemExit):
        set_plan_main(["--workspace", "wsp_x", "--plan", "gold"])


async def test_real_calls_reserve_then_debit_per_call(api, sessions):
    client, headers, _, settings = api
    auth = headers()
    settings.telephony_mode = "twilio"
    body = {"name": "Clinic", "description": "Synthetic example", "phone_number": "+14155550142"}
    agent = (await client.post("/agents", headers=auth, json=body)).json()
    target = f"/agents/{agent['id']}"
    attestation = {"kind": "owned", "attested": True}
    assert (
        await client.post(f"{target}/authorise", headers=auth, json=attestation)
    ).status_code == 200
    other = (await client.post("/agents", headers=auth, json=body)).json()
    denied = await client.post(f"/agents/{other['id']}/authorise", headers=auth, json=attestation)
    assert denied.json()["error"]["code"] == "real_agent_limit"
    async with sessions() as session:
        workspace = await session.scalar(
            select(m.Workspace).where(m.Workspace.scope_key == "org_alpha")
        )
        workspace_id = workspace.id

    async def submit(seconds):
        return await client.post(
            f"{target}/test-call",
            headers=auth,
            json={
                "budget_cents": 100,
                "max_call_duration_ms": seconds * 1000,
            },
        )

    async def complete(response, index, seconds):
        assert response.status_code == 202, response.text
        call_id = response.json()["id"]
        path = f"/twilio/status?workspace_id={workspace_id}&call_id={call_id}"
        data = {
            "CallSid": f"CA{index:032x}",
            "AccountSid": settings.twilio_account_sid,
            "CallStatus": "completed",
            "CallDuration": str(seconds),
        }
        signature = RequestValidator(
            settings.twilio_auth_token.get_secret_value()
        ).compute_signature(settings.public_base_url + path, data)
        for _ in range(2):
            callback = await client.post(path, data=data, headers={"X-Twilio-Signature": signature})
            assert callback.status_code == 200, callback.text

    for index in range(9):
        await complete(await submit(180), index, 180 if index < 8 else 121)
    attempts = await asyncio.gather(submit(61), submit(61))
    accepted, refused = sorted(attempts, key=lambda response: response.status_code)
    assert refused.status_code == 429, refused.text
    assert refused.json()["error"] == {
        "code": "insufficient_credits",
        "message": "The run needs more call credits than are available",
        "details": {"needed": 2, "remaining": 1, "upgrade_url": "/pricing"},
    }
    await complete(accepted, 9, 61)
    await complete(await submit(60), 10, 60)
    usage = (await client.get("/workspace/usage", headers=auth)).json()
    assert usage["credits_used"] == 30
    assert usage["credits_remaining"] == 0
    assert sum(day["spend_cents"] for day in usage["spend_per_day"]) == 750
    assert (await submit(60)).status_code == 429
    settings.telephony_mode = "simulated"
    assert (await submit(180)).status_code == 202
    assert (await client.get("/workspace/usage", headers=auth)).json() == usage
