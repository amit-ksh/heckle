import re

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel

from heckle.api.main import create_app
from heckle.core.config import Settings
from heckle.core.ids import new_id
from heckle.llm.client import FakeLLMClient
from heckle.tools.export_openapi import export_openapi


def test_health_and_readiness():
    with TestClient(create_app()) as client:
        response = client.get("/health")
        assert response.status_code == 200
        assert response.json() == {"status": "ok", "version": client.app.version}
        assert response.headers["x-request-id"]
        readiness = client.get("/health/ready")
        assert readiness.status_code == 200
        assert readiness.json()["llm_provider"] == client.app.state.settings.llm_provider
        assert isinstance(readiness.json()["queue_depth"], int)


@pytest.mark.parametrize(
    ("field", "unavailable_url"),
    [
        ("database_url", "postgresql+asyncpg://heckle:heckle@127.0.0.1:1/heckle"),
        ("redis_url", "redis://127.0.0.1:1/0"),
    ],
)
def test_readiness_reports_unavailable_dependencies(field, unavailable_url):
    settings = Settings(**{field: unavailable_url})
    with TestClient(create_app(settings)) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/health/ready").status_code == 503


def test_settings_load_env_file_and_environment_overrides(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text(
        "ANTHROPIC_API_KEY=fake\nR2_BUCKET=from-file\nNEXT_PUBLIC_USE_MOCKS=true\n",
        encoding="utf-8",
    )
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    monkeypatch.setenv("R2_BUCKET", "from-environment")

    settings = Settings(_env_file=env)

    assert settings.anthropic_api_key.get_secret_value() == "fake"
    assert settings.r2_bucket == "from-environment"
    assert settings.llm_provider == "gemini"
    assert settings.llm_fast_model == "gemini-flash-latest"
    assert settings.llm_smart_model == "gemini-pro-latest"


def test_openapi_export_is_deterministic(tmp_path):
    first = tmp_path / "first.json"
    second = tmp_path / "second.json"
    export_openapi(first)
    export_openapi(second)
    assert first.read_bytes() == second.read_bytes()
    assert b'"/health/ready"' in first.read_bytes()


def test_prefixed_ids_are_ulids():
    ids = {new_id("agt") for _ in range(100)}
    assert len(ids) == 100
    assert all(re.fullmatch(r"agt_[0-7][0-9A-HJKMNP-TV-Z]{25}", value) for value in ids)


async def test_fake_llm_supports_all_completion_modes():
    class Result(BaseModel):
        outcome: str

    fake = FakeLLMClient('{"outcome":"pass"}')

    assert await fake.complete("Judge this call") == '{"outcome":"pass"}'
    assert [chunk async for chunk in fake.stream("Judge this call")] == ['{"outcome":"pass"}']
    assert await fake.structured("Judge this call", Result) == Result(outcome="pass")
