import json
from types import MappingProxyType
from unittest.mock import AsyncMock, MagicMock

import pytest
from arq.jobs import Job
from google.genai import types
from google.genai.errors import ClientError
from pydantic import BaseModel
from sqlalchemy import select
from test_api import api as api
from test_api import run_analysis_worker
from test_b8 import demo_api as demo_api
from test_data_model import isolated_db as isolated_db
from test_data_model import sessions as sessions

from heckle.api.imports import ScenarioDraft
from heckle.api.schemas import ScenarioCreate
from heckle.core.config import Settings
from heckle.domain.models import Workspace
from heckle.judge.analysis import ClaimChecks, ClaimLedger, DimensionVerdicts, Summary
from heckle.llm import LLMRefusal, create_llm_client
from heckle.llm.anthropic import AnthropicLLMClient
from heckle.llm.structured import serving_schema
from heckle.tools.list_models import list_models
from heckle.workers.generation import GeneratedGauntlet, fallback
from heckle.workers.queue import job_key


class Result(BaseModel):
    result: int


def response(text):
    return types.GenerateContentResponse(
        candidates=[types.Candidate(content=types.Content(parts=[types.Part(text=text)]))]
    )


async def items(*values):
    for value in values:
        yield value


@pytest.fixture
def gemini(monkeypatch):
    client = MagicMock()
    sdk = client.__enter__.return_value.aio.__aenter__.return_value
    sdk.models.generate_content = AsyncMock(return_value=response("Complete"))
    sdk.models.generate_content_stream = AsyncMock(return_value=items(response("A"), response("B")))
    sdk.models.list = AsyncMock(return_value=items(types.Model(name="models/mock")))
    constructor = MagicMock(return_value=client)
    monkeypatch.setattr("heckle.llm.gemini.genai.Client", constructor)
    settings = Settings(
        _env_file=None,
        llm_provider="gemini",
        gemini_api_key="offline",
        llm_fast_model="fast-model",
        llm_smart_model="smart-model",
    )
    return create_llm_client(settings), sdk, constructor, settings


async def test_gemini_uses_configured_models_and_validates_json(gemini):
    client, sdk, constructor, _ = gemini
    assert await client.complete("Judge", system="System") == "Complete"
    assert sdk.models.generate_content.call_args.kwargs["model"] == "smart-model"
    assert sdk.models.generate_content.call_args.kwargs["config"].system_instruction == "System"
    assert [word async for word in client.stream("Hello")] == ["A", "B"]
    assert sdk.models.generate_content_stream.call_args.kwargs["model"] == "fast-model"
    sdk.models.generate_content.return_value = response('{"result":3}')
    assert await client.structured("Count", Result) == Result(result=3)
    config = sdk.models.generate_content.call_args.kwargs["config"]
    assert config.response_json_schema == {
        "type": "object",
        "properties": {"result": {"type": "integer"}},
        "required": ["result"],
    }
    assert config.response_mime_type == "application/json"
    options = constructor.call_args.kwargs["http_options"]
    assert options.timeout == 30_000 and options.retry_options.attempts == 3


async def test_gemini_maps_refusal_modes(gemini):
    client, sdk, _, _ = gemini
    sdk.models.generate_content.return_value = types.GenerateContentResponse(
        prompt_feedback=types.GenerateContentResponsePromptFeedback(block_reason="SAFETY"),
    )
    with pytest.raises(LLMRefusal, match="safety_block"):
        await client.complete("Check")
    sdk.models.generate_content.return_value = response(" ")
    with pytest.raises(LLMRefusal, match="empty_response"):
        await client.complete("Check")
    sdk.models.generate_content_stream.return_value = items(types.GenerateContentResponse())
    with pytest.raises(LLMRefusal, match="empty_response"):
        async for _ in client.stream("Check"):
            pytest.fail("An empty stream emitted a chunk")
    sdk.models.generate_content.return_value = response('{"result":"invalid"}')
    with pytest.raises(LLMRefusal, match="invalid_output"):
        await client.structured("Check", Result)


async def test_gemini_logs_cumulative_provider_usage(gemini, capsys):
    from heckle.core.logging import configure_logging

    configure_logging()
    client, sdk, _, _ = gemini
    first, last = response("A"), response("B")
    first.usage_metadata = types.GenerateContentResponseUsageMetadata(
        prompt_token_count=30, candidates_token_count=2
    )
    last.usage_metadata = types.GenerateContentResponseUsageMetadata(
        candidates_token_count=5, thoughts_token_count=3
    )
    sdk.models.generate_content_stream.return_value = items(first, last)
    assert [chunk async for chunk in client.stream("Check")] == ["A", "B"]
    logged = json.loads(capsys.readouterr().out)
    assert (logged["input_tokens"], logged["output_tokens"]) == (30, 8)
    assert logged["duration_ms"] >= 0


async def test_list_models_uses_provider_key(gemini, capsys):
    _, _, constructor, settings = gemini
    await list_models(settings)
    assert capsys.readouterr().out == "models/mock\n"
    assert constructor.call_args.kwargs["api_key"] == "offline"


def test_anthropic_can_be_selected():
    assert isinstance(
        create_llm_client(Settings(_env_file=None, llm_provider="anthropic")),
        AnthropicLLMClient,
    )


def provider_error(code, message):
    return ClientError(code, {"error": {"message": message}}, MappingProxyType({}))


@pytest.mark.parametrize(
    "model",
    [
        GeneratedGauntlet,
        ScenarioCreate,
        ScenarioDraft,
        Summary,
        ClaimLedger,
        ClaimChecks,
        DimensionVerdicts,
    ],
)
def test_gemini_serving_schema_has_bounded_constraints(model):
    def visit(value, depth=0):
        if isinstance(value, dict):
            assert {"minimum", "maximum", "maxItems", "pattern", "format", "enum"}.isdisjoint(value)
            assert depth <= 12
            for child in value.values():
                visit(child, depth + 1)
        elif isinstance(value, list):
            for child in value:
                visit(child, depth + 1)

    schema = serving_schema(model.model_json_schema())
    assert schema["type"] == "object"
    assert schema["properties"]
    visit(schema)


async def test_gemini_repairs_nested_import_dials_before_validation(gemini):
    client, sdk, _, _ = gemini
    draft = {
        "title": "Book a visit",
        "goal": "Book a visit on Friday",
        "expected_behaviour": "Confirm the date",
        "pass_criteria": ["Confirm Friday"],
        "fail_conditions": ["Confirm a different day"],
        "custom_heckler": {
            "name": "Taylor Example",
            "attitude": "Friendly",
            "what_it_tests": "Date confirmation",
            "traits": {"goal_style": "Direct", "pace": "Slow", "patience": "High"},
            "behaviour_rules": [{"instruction": "Ask for Friday"}],
            "dials": {"hostility": -2, "patience": 12},
            "category": "unknown",
            "notes": "Extra model commentary",
        },
    }
    sdk.models.generate_content.return_value = response(json.dumps(draft))
    output = await client.structured("Draft a scenario", ScenarioDraft)
    assert output.custom_heckler.dials.hostility == 0
    assert output.custom_heckler.dials.patience == 10
    assert output.custom_heckler.category == "behaviour"
    assert sdk.models.generate_content.await_count == 1
    draft["heckler_id"] = "hkl_00000000000000000000000001"
    sdk.models.generate_content.return_value = response(json.dumps(draft))
    with pytest.raises(LLMRefusal, match="invalid_output"):
        await client.structured("Draft a scenario", ScenarioDraft)


async def test_gemini_does_not_repair_evidence_timestamps(gemini):
    client, sdk, _, _ = gemini
    sdk.models.generate_content.return_value = response(
        '{"claims":[{"statement":"Booked Friday",'
        '"source":{"turn_id":"t1","quote":"Booked Friday","at_ms":-1}}]}'
    )
    with pytest.raises(LLMRefusal, match="invalid_output"):
        await client.structured("Extract claims", ClaimLedger)


@pytest.mark.parametrize(
    ("message", "attempts"), [("Invalid model configuration", 1), ("Schema too complex", 2)]
)
async def test_gemini_only_retries_schema_errors_once(gemini, message, attempts):
    client, sdk, _, _ = gemini
    sdk.models.generate_content.side_effect = provider_error(400, message)
    with pytest.raises(ClientError):
        await client.structured("Count", Result)
    assert sdk.models.generate_content.await_count == attempts


async def test_regeneration_exposes_a_safe_provider_failure(demo_api, sessions, gemini):
    _, sdk, _, gemini_settings = gemini
    client, headers, agent, _ = demo_api
    settings = client._transport.app.state.settings
    settings.llm_provider = "gemini"
    settings.gemini_api_key = gemini_settings.gemini_api_key
    sdk.models.generate_content.side_effect = provider_error(429, "private provider detail")
    auth = headers()
    gauntlets = (await client.get(f"/gauntlets?agent_id={agent['id']}", headers=auth)).json()
    booking = next(row for row in gauntlets["items"] if row["name"] == "Booking basics")
    original = booking["scenarios"][0]
    path = f"/scenarios/{original['id']}/regenerate"
    queued = await client.post(path, headers=auth)
    assert queued.status_code == 202, queued.text
    await run_analysis_worker(client, sessions)
    result = (await client.get(f"{path}/{queued.json()['job_id']}", headers=auth)).json()
    assert result["status"] == "failed"
    assert result["generation_error"] == "The provider is rate limited. Try again later."
    assert result["scenario"] is None


@pytest.mark.parametrize("unavailable", [False, True])
async def test_gauntlet_generation_through_worker(api, sessions, gemini, unavailable):
    _, sdk, _, gemini_settings = gemini
    client, headers, _, settings = api
    settings.llm_provider = "gemini"
    settings.gemini_api_key = gemini_settings.gemini_api_key
    scenarios = fallback(5).model_dump(mode="json")["scenarios"]
    scenarios[0]["severity"] = "unknown"
    scenarios[0]["max_call_duration_ms"] = 4_000_000
    scenarios[0]["truth_facts"] = [{"key": f"fact_{i}", "value": "example"} for i in range(21)]
    scenarios[1]["max_call_duration_ms"] = 119_999

    def generate_content(*, model, contents, config):
        if unavailable:
            raise provider_error(503, "private provider detail")
        if config.response_json_schema is not None:
            raise provider_error(400, "The specified schema produces too many states")
        assert config.response_mime_type == "application/json"
        assert "max_call_duration_ms" in contents and "scenario_count" in contents
        return response(json.dumps({"scenarios": scenarios}))

    sdk.models.generate_content.side_effect = generate_content
    auth = headers()
    agent = await client.post(
        "/agents",
        headers=auth,
        json={
            "name": "Support",
            "description": "Books appointments",
            "phone_number": "+14155550142",
        },
    )
    assert agent.status_code == 201, agent.text
    started = await client.post(
        f"/agents/{agent.json()['id']}/gauntlets:generate", headers=auth, json={}
    )
    assert started.status_code == 201, started.text
    gauntlet_id = started.json()["id"]
    await run_analysis_worker(client, sessions)
    detail = (await client.get(f"/gauntlets/{gauntlet_id}", headers=auth)).json()
    if unavailable:
        assert detail["generation_status"] == "failed"
        assert detail["scenarios"] == []
        assert detail.get("generation_error")
        assert "private provider detail" not in detail["generation_error"]
        app = client._transport.app
        async with sessions() as session:
            workspace_id = await session.scalar(
                select(Workspace.id).where(Workspace.clerk_org_id == "org_alpha")
            )
        job = Job(
            job_key("generate", workspace_id, gauntlet_id, queue=app.state.queue_name),
            app.state.redis,
            _queue_name=f"{app.state.queue_name}:analysis",
        )
        result = await job.result_info()
        assert result is not None and not result.success
        assert result.result.status_code == 503
        assert sdk.models.generate_content.await_count == 3
    else:
        assert detail["generation_status"] == "ready"
        assert detail["generation_error"] is None
        assert len(detail["scenarios"]) == 5
        repaired = next(row for row in detail["scenarios"] if row["title"] == scenarios[0]["title"])
        assert repaired["severity"] == "medium"
        assert repaired["max_call_duration_ms"] == 3_600_000
        assert len(repaired["truth_facts"]) == 20
        rounded = next(row for row in detail["scenarios"] if row["title"] == scenarios[1]["title"])
        assert rounded["max_call_duration_ms"] == 120_000
        assert sdk.models.generate_content.await_count == 2
