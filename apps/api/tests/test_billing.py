import asyncio
import base64
import hmac
import json
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import SecretStr
from sqlalchemy import select
from test_api import api as api
from test_b18 import create_key
from test_data_model import isolated_db as isolated_db
from test_data_model import sessions as sessions
from twilio.request_validator import RequestValidator

from heckle.api.permissions import billing_claims
from heckle.domain import models as m
from heckle.domain.credits import calendar_month


@pytest.mark.parametrize(
    ("plan", "features", "organization", "expected"),
    [
        (
            "o:team",
            "o:roles,o:ci_gate,o:alerts,u:security_pack",
            True,
            (
                "team",
                {"roles", "ci_gate", "alerts"},
            ),
        ),
        (
            ["u:team", False, " org:pro "],
            ["o:custom_hecklers,o:unknown", {}, "o:security_pack"],
            True,
            ("pro", {"custom_hecklers", "security_pack"}),
        ),
        ("u:pro,o:team", "org:roles,user:custom_hecklers", False, ("pro", {"custom_hecklers"})),
        ("o:pro,o:team", {"o:roles": True}, True, ("free", set())),
        (None, None, True, (None, set())),
        ("team", "roles", True, (None, set())),
        ("o:unknown", 42, True, (None, set())),
    ],
)
def test_claim_parsing(plan, features, organization, expected):
    assert billing_claims(plan, features, organization=organization) == expected


async def test_signed_claims_gate_workspace_features(api):
    client, headers, requests, _ = api
    path = "/workspace/usage"
    fallback = (await client.get(path, headers=headers(pla="u:team", fea=["u:roles", None]))).json()
    assert fallback == {
        "plan": "free",
        "credits_granted": 30,
        "credits_used": 0,
        "credits_remaining": 30,
        "reset_at": calendar_month(datetime.now(UTC))[1].isoformat().replace("+00:00", "Z"),
        "spend_per_day": [],
    }
    assert (
        await client.get("/workspace/members", headers=headers(fea="u:roles"))
    ).status_code == 403
    assert (
        await client.get("/workspace/members", headers=headers(pla="o:team", fea="o:roles"))
    ).status_code == 200
    body = {"name": "Example", "base_heckler_id": f"hkl_{3:026d}"}
    denied = await client.post("/hecklers", headers=headers(pla="o:pro"), json=body)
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


@pytest.mark.parametrize(
    ("org", "pla", "features"),
    [
        (None, "u:free_user", {}),
        ("org_alpha", "o:free_org", {}),
        ("org_alpha", "o:unknown", {"fea": "o:unknown"}),
    ],
)
async def test_clerk_default_plan_uses_team_for_workspace_and_ci(api, sessions, org, pla, features):
    client, headers, _, settings = api
    settings.billing_default_plan = "team"
    settings.api_key_pepper = SecretStr("local-ci-pepper")
    auth = headers(org=org, pla=pla, **features)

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


async def test_legacy_free_snapshot_recovers_on_clerk_request(api, sessions):
    client, headers, _, settings = api
    settings.api_key_pepper = SecretStr("local-ci-pepper")
    assert (await client.get("/workspace/usage", headers=headers())).status_code == 200
    async with sessions.begin() as session:
        workspace = await session.scalar(select(m.Workspace))
        workspace.billing_features = []
        workspace.billing_observed_at = 1

    settings.billing_default_plan = "team"
    auth = headers(pla="o:unknown")
    assert (await client.get("/workspace", headers=auth)).json()["plan"] == "team"
    _, bearer = await create_key(client, auth)
    assert (await client.get("/workspace", headers=bearer)).json()["plan"] == "team"
    assert (await client.get(f"/ci/checks/ci_{'0' * 26}", headers=bearer)).status_code == 404
    async with sessions() as session:
        workspace = await session.scalar(select(m.Workspace))
        assert workspace.billing_features is None
        assert workspace.billing_observed_at is None


async def test_recognized_plan_and_feature_claims_are_persisted(api, sessions):
    client, headers, _, settings = api
    settings.billing_default_plan = "team"
    auth = headers(pla="o:pro", fea="o:custom_hecklers,o:ci_gate,o:alerts,o:unknown")
    assert (await client.get("/workspace", headers=auth)).json()["plan"] == "pro"
    assert (await client.get("/workspace/members", headers=auth)).status_code == 403
    async with sessions() as session:
        workspace = await session.scalar(select(m.Workspace))
        assert workspace.plan == "pro"
        assert workspace.billing_features == ["custom_hecklers"]


async def test_recognized_feature_without_a_plan_persists_the_effective_plan(api, sessions):
    client, headers, _, settings = api
    settings.billing_default_plan = "team"
    auth = headers(pla="o:free_org", fea="o:ci_gate,o:unknown")
    assert (await client.get("/workspace", headers=auth)).json()["plan"] == "team"
    assert (await client.get("/workspace/members", headers=auth)).status_code == 403
    async with sessions() as session:
        workspace = await session.scalar(select(m.Workspace))
        assert workspace.plan == "team"
        assert workspace.billing_features == ["ci_gate"]


async def test_explicit_free_snapshot_survives_a_clerk_default_claim(api):
    client, headers, _, settings = api
    settings.billing_default_plan = "team"
    assert (await client.get("/workspace", headers=headers(pla="o:free"))).json()["plan"] == "free"
    assert (await client.get("/workspace", headers=headers())).json()["plan"] == "free"
    default_claim = headers(pla="o:free_org")
    assert (await client.get("/workspace", headers=default_claim)).json()["plan"] == "free"
    assert (await client.get("/workspace/members", headers=default_claim)).status_code == 403


async def test_renewal_webhooks_are_scoped_and_idempotent(api, sessions):
    client, headers, _, settings = api
    secret = b"billing-webhook-test"
    settings.clerk_webhook_secret = SecretStr("whsec_" + base64.b64encode(secret).decode())
    now = datetime.now(UTC)
    start = now - timedelta(days=3)
    reset = start + timedelta(days=30)

    def millis(at):
        return int(at.timestamp() * 1000)

    payer = {"organization_id": "org_alpha", "organization_name": "Billing Example"}
    item = {
        "status": "active",
        "plan": {"slug": "pro"},
        "period_start": millis(start),
        "period_end": millis(reset),
    }

    async def webhook(kind, data, timestamp, *, key=secret):
        message = json.dumps({"type": kind, "timestamp": millis(timestamp), "data": data}).encode()
        sent = str(int(now.timestamp()))
        signature = hmac.digest(key, f"msg_billing.{sent}.".encode() + message, "sha256")
        return await client.post(
            "/webhooks/clerk",
            content=message,
            headers={
                "svix-id": "msg_billing",
                "svix-timestamp": sent,
                "svix-signature": "v1," + base64.b64encode(signature).decode(),
            },
        )

    previous = item | {
        "period_start": millis(start - timedelta(days=30)),
        "period_end": millis(start),
    }
    parent = {"payer": payer, "items": [previous, item | {"status": "upcoming"}]}
    assert (await webhook("subscription.created", parent, start, key=b"wrong")).status_code == 401
    assert (await webhook("subscription.active", parent, start)).status_code == 200
    renewal = item | {"payer": payer}
    assert (await webhook("subscriptionItem.updated", renewal, now)).status_code == 200
    assert (
        await webhook("subscription.updated", {"payer": payer, "items": [item]}, now)
    ).status_code == 200
    stale = renewal | {"period_end": millis(reset + timedelta(days=2))}
    assert (await webhook("subscriptionItem.active", stale, start)).status_code == 200
    assert (await webhook("subscription.pastDue", parent, now)).status_code == 200

    async with sessions() as session:
        rows = (
            await session.scalars(select(m.CreditGrant).order_by(m.CreditGrant.starts_at))
        ).all()
        assert [row.amount for row in rows] == [300, 300]
        assert rows[0].reset_at == rows[1].starts_at

    settings.billing_default_plan = "team"
    unrecognized = headers(pla="o:free_org")
    assert (await client.get("/workspace", headers=unrecognized)).json()["plan"] == "pro"
    assert (await client.get("/workspace/members", headers=unrecognized)).status_code == 403
    usage = (await client.get("/workspace/usage", headers=headers(pla="o:pro"))).json()
    assert usage["credits_granted"] == usage["credits_remaining"] == 300
    assert millis(datetime.fromisoformat(usage["reset_at"])) == millis(reset)
    assert (await client.get("/workspace", headers=headers(pla="o:team"))).json()["plan"] == "team"
    other = (await client.get("/workspace/usage", headers=headers(org="org_beta"))).json()
    assert other["credits_remaining"] == 1000

    data = {"payer": payer, "items": [{"status": "active", "plan": {"slug": "free"}}]}
    assert (await webhook("subscription.updated", data, datetime.now(UTC))).status_code == 200
    assert (await client.get("/workspace", headers=unrecognized)).json()["plan"] == "free"
    async with sessions.begin() as session:
        workspace = await session.scalar(
            select(m.Workspace).where(m.Workspace.clerk_org_id == "org_alpha")
        )
        workspace.billing_source = None
    assert (await client.get("/workspace", headers=unrecognized)).json()["plan"] == "free"
    assert (await client.get("/workspace/members", headers=unrecognized)).status_code == 403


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
            select(m.Workspace).where(m.Workspace.clerk_org_id == "org_alpha")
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
