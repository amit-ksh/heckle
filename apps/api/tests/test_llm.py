import json
from unittest.mock import AsyncMock, MagicMock

import pytest
from google.genai import types
from pydantic import BaseModel

from heckle.core.config import Settings
from heckle.llm import LLMRefusal, create_llm_client
from heckle.llm.anthropic import AnthropicLLMClient
from heckle.tools.list_models import list_models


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
    assert config.response_json_schema == Result.model_json_schema()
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
