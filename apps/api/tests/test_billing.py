import asyncio
import base64
import hmac
import json
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import SecretStr
from sqlalchemy import select
from test_api import api as api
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
        (None, None, True, ("free", set())),
        ("team", "roles", True, ("free", set())),
        ("o:unknown", 42, True, ("free", set())),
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
    usage = (await client.get("/workspace/usage", headers=headers(pla="o:pro"))).json()
    assert usage["credits_granted"] == usage["credits_remaining"] == 300
    assert millis(datetime.fromisoformat(usage["reset_at"])) == millis(reset)
    assert (await client.get("/workspace", headers=headers(pla="o:team"))).json()["plan"] == "team"
    other = (await client.get("/workspace/usage", headers=headers(org="org_beta"))).json()
    assert other["credits_remaining"] == 30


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
    assert sum(day["spend_cents"] for day in usage["spend_per_day"]) == 701
    assert (await submit(60)).status_code == 429
    settings.telephony_mode = "simulated"
    assert (await submit(180)).status_code == 202
    assert (await client.get("/workspace/usage", headers=auth)).json() == usage


def test_default_plan_applies_only_without_billing_claim():
    from heckle.api.auth import RequestContext, with_default_plan
    from heckle.core.config import Settings

    ctx = RequestContext("wsp_1", "mem_1", "admin")
    team = Settings(billing_default_plan="team")
    applied = with_default_plan(ctx, {"sub": "user_1"}, team)
    assert applied.plan == "team"
    assert {"custom_hecklers", "security_pack", "roles", "ci_gate", "alerts"} <= applied.features
    pro = with_default_plan(ctx, {"sub": "user_1"}, Settings(billing_default_plan="pro"))
    assert pro.plan == "pro" and "custom_hecklers" in pro.features and "roles" not in pro.features
    # A real (even free) billing claim always wins over the fallback.
    assert with_default_plan(ctx, {"sub": "user_1", "pla": "o:free"}, team) is ctx
    # The production default leaves the context untouched.
    assert with_default_plan(ctx, {"sub": "user_1"}, Settings()) is ctx
