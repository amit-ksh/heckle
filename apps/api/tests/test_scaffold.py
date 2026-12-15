import os
import re
import subprocess
import sys
from pathlib import Path
from textwrap import dedent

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


def test_settings_ignore_developer_configuration(tmp_path):
    (tmp_path / ".env").write_text(
        "BILLING_DEFAULT_PLAN=team\nTELEPHONY_MODE=twilio\n", encoding="utf-8"
    )
    (tmp_path / "test_settings.py").write_text(
        dedent("""\
            from heckle.core.config import Settings

            def test_settings_defaults():
                settings = Settings()
                assert settings.billing_default_plan == "free"
                assert settings.telephony_mode == "simulated"
                assert settings.environment == "test"
                assert settings.llm_provider == "bedrock"
                assert settings.aws_region == "ap-southeast-2"
                assert settings.llm_fast_model == ""
                assert settings.cors_origins == ["http://localhost:3000"]
                assert settings.telephony_price_per_minute_cents == 25
        """),
        encoding="utf-8",
    )
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-p", "conftest"],
        cwd=tmp_path,
        env=os.environ
        | {
            "PYTHONPATH": str(Path(__file__).resolve().parent),
            "ENVIRONMENT": "dev",
            "LLM_PROVIDER": "fake",
            "CORS_ORIGINS": '["https://developer.example"]',
            "TELEPHONY_CENTS_PER_MINUTE": "99",
        },
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_settings_allow_explicit_environment_overrides(monkeypatch):
    monkeypatch.setenv("RECORDINGS_BUCKET", "from-environment")
    monkeypatch.setenv("LLM_FAST_MODEL", "fast-model")

    settings = Settings()

    assert settings.recordings_bucket == "from-environment"
    assert settings.llm_provider == "bedrock"
    assert settings.llm_fast_model == "fast-model"
    assert settings.llm_smart_model == ""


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
