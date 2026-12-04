import json
from decimal import Decimal

import pytest
from arq import Retry
from test_api import api as api
from test_data_model import create_call
from test_data_model import isolated_db as isolated_db
from test_data_model import sessions as sessions
from twilio.request_validator import RequestValidator

from heckle.core.config import TokenPrice
from heckle.domain import models as m
from heckle.domain.repo import CallRepository, WorkspaceScopedRepository
from heckle.gateway.events import Event
from heckle.gateway.streams import stream_sink
from heckle.llm.usage import llm_request
from heckle.tools.judge_eval import load_fixtures
from heckle.workers.judging import judge
from heckle.workers.orchestrator import dial
from heckle.workers.worker import logged_job


async def test_judge_groups_related_findings_and_charges_retried_usage(api, sessions, capsys):
    client, headers, _, settings = api
    app = client._transport.app
    case = load_fixtures()[0]
    async with sessions.begin() as session:
        workspace, agent, run, call = await create_call(session, "Book callers at the revised time")
        workspace.clerk_org_id = "org_alpha"
        agent.authorisation_kind = m.AuthorisationKind.OWNED
        agent.authorisation_attested_by = "user_alex"
        call.status = m.CallStatus.JUDGING
        call.scenario_snapshot = case.scenario | {"severity": "critical"}
        next_call = await CallRepository(session, workspace.id).add(
            run_id=run.id, scenario_id=call.scenario_id, scenario_snapshot={}
        )

    settings = settings.model_copy(
        update={
            "llm_provider": "gemini",
            "llm_prices_per_million": {
                tier: TokenPrice(input=1000, output=2000) for tier in ("fast", "smart")
            },
        }
    )
    sink = stream_sink(app.state.redis, app.state.settings.redis_key_prefix)
    for event in case.events[:-1]:
        await sink(call.id, event)
    end = case.events[-1]
    await sink(
        call.id,
        Event(
            seq=end.seq,
            offset_ms=end.offset_ms,
            type="llm_usage",
            data={"tier": "fast", "input_tokens": 30, "output_tokens": 10},
        ),
    )
    await sink(call.id, end.model_copy(update={"seq": end.seq + 1}))

    class RecordedJudge:
        failed = False

        async def structured(self, prompt, schema, *, system=""):
            with llm_request("gemini", settings.llm_smart_model, "smart") as usage:
                usage.input_tokens, usage.output_tokens = 100, 20
                if not self.failed:
                    self.failed = True
                    raise RuntimeError("Simulated provider failure after a billed request")
                data = json.loads(prompt)
                recorded = json.dumps(case.recorded[schema.__name__])
                source_turns = (event for event in case.events if event.type == "turn")
                for original, new in zip(source_turns, data["turns"], strict=True):
                    recorded = recorded.replace(
                        json.dumps(f"turn-{original.seq}"), json.dumps(new["id"])
                    )
                return schema.model_validate_json(recorded)

    context = {
        "sessions": sessions,
        "settings": settings,
        "redis": app.state.redis,
        "queue_name": app.state.queue_name,
        "llm": RecordedJudge(),
        "job_id": "judge-test",
        "job_try": 1,
    }
    with pytest.raises(Retry):
        await logged_job(judge)(context, workspace.id, call.id)
    context["job_try"] = 2
    await logged_job(judge)(context, workspace.id, call.id)
    await logged_job(judge)(context, workspace.id, call.id)
    logs = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    retry = next(log for log in logs if log["event"] == "worker_job_retry")
    assert retry["reason"] == "RuntimeError"
    assert any(log["event"] == "worker_job_finished" and log["duration_ms"] >= 0 for log in logs)

    response = await client.get(f"/calls/{call.id}", headers=headers())
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["actual_cost_cents"] == 75
    claim = body["claims"][0]
    assert claim["text"] == "You're booked for Tuesday at 3 PM."
    assert claim["summary"] == "T1 stated the final appointment time."
    evidence = claim["receipt"]["evidence"]
    assert len(evidence) == len({item["turn_id"] for item in evidence}) == 4
    assert [item["offset_ms"] for item in evidence] == sorted(
        item["offset_ms"] for item in evidence
    )
    assert any("move that to 4 PM" in item["quote"] for item in evidence)
    outcomes = {verdict["dimension"]: verdict["outcome"] for verdict in body["verdicts"]}
    assert outcomes["instruction_following"] == "inconclusive"
    assert outcomes["context"] == outcomes["task_outcome"] == "fail"
    findings = (await client.get("/findings", headers=headers())).json()["items"]
    assert len(findings) == 1
    assert findings[0]["severity"] == "critical"
    assert set(findings[0]["dimensions"]) == {"claim_truth", "context", "task_outcome"}

    await dial(context, workspace.id, next_call.id)
    response = await client.get(f"/runs/{run.id}", headers=headers())
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["actual_cost_cents"] == 75
    assert next(c for c in body["calls"] if c["id"] == next_call.id)["status"] == "cancelled"
    async with sessions() as session:
        (ledger,) = await WorkspaceScopedRepository(session, workspace.id, m.CostLedger).list(
            m.CostLedger.call_id == call.id
        )
        assert ledger.twilio_minutes == ledger.twilio_cost == 0
        assert ledger.llm_cost == Decimal("0.75")
        assert ledger.breakdown["fast"] == {"input_tokens": 30, "output_tokens": 10}
        assert ledger.breakdown["smart"] == {"input_tokens": 500, "output_tokens": 100}


async def test_signed_twilio_duration_is_charged_once(api, sessions):
    client, headers, _, settings = api
    app = client._transport.app
    app.state.settings = settings.model_copy(
        update={"telephony_mode": "twilio", "telephony_price_per_minute_cents": 40}
    )
    sid = "CA" + "9" * 32
    async with sessions.begin() as session:
        workspace, _, run, call = await create_call(session, "Connection check")
        workspace.clerk_org_id = "org_alpha"
        call.scenario_snapshot = {"connection_check": True}
        call.twilio_call_sid = sid
        call.status = m.CallStatus.DIALING

    path = f"/twilio/status?workspace_id={workspace.id}"
    data = {
        "CallSid": sid,
        "CallStatus": "completed",
        "CallDuration": "90",
        "AccountSid": settings.twilio_account_sid,
    }
    signature = RequestValidator(settings.twilio_auth_token.get_secret_value()).compute_signature(
        settings.public_base_url + path, data
    )
    for _ in range(2):
        response = await client.post(path, data=data, headers={"X-Twilio-Signature": signature})
        assert response.status_code == 200, response.text
    view = (await client.get(f"/runs/{run.id}", headers=headers())).json()
    assert view["actual_cost_cents"] == view["calls"][0]["actual_cost_cents"] == 80
    async with sessions() as session:
        (ledger,) = await WorkspaceScopedRepository(session, workspace.id, m.CostLedger).list(
            m.CostLedger.call_id == call.id
        )
        assert ledger.twilio_minutes == Decimal("1.5")
        assert ledger.twilio_cost == Decimal("0.80")
        assert ledger.llm_tokens == 0
