import asyncio
import json
import os
import sys
import time

import httpx
import pytest
from pydantic import SecretStr, ValidationError
from sqlalchemy import event, text
from sqlalchemy.engine import make_url
from test_api import api as api
from test_data_model import isolated_db as isolated_db
from test_data_model import sessions as sessions

from heckle.core.config import Settings
from heckle.core.database import database_engine
from heckle.tools.entrypoint import MIGRATION_LOCK_KEY, migrate_with_lock
from heckle.tools.entrypoint import main as entrypoint
from heckle.tools.smoke import smoke

WEB = "https://app.example.com"


SECRET = {
    "username": "heckle_admin",
    "password": "p@ss/w:rd#1",
    "host": "db.example.internal",
    "port": 5432,
    "dbname": "heckle",
}
VALID_PRODUCTION = {
    "environment": "production",
    "database_url": "postgresql://user:pass@db.example.com/heckle?sslmode=require",
    "auth_issuer": "https://auth.example.com",
    "api_key_pepper": "abcdefghijklmnopqrstuvwxyz0123456789",
    "public_base_url": "https://api.example.com",
    "cors_origins": [WEB],
    "recordings_bucket": "heckle-recordings",
    "llm_fast_model": "fast-model",
    "llm_smart_model": "smart-model",
}


def test_production_reports_all_invalid_settings_without_leaking_secrets():
    with pytest.raises(ValidationError) as error:
        Settings(
            _env_file=None,
            environment="production",
            database_url="postgresql://user:pass@db.example.com/heckle?sslmode=disable",
            auth_issuer="http://auth.example.com",
            api_key_pepper="short-sensitive-pepper",
            cors_origins=[WEB, "https://sub.localhost:3000"],
            telephony_mode="twilio",
        )
    message = str(error.value)
    for name in (
        "DATABASE_URL",
        "AUTH_ISSUER",
        "API_KEY_PEPPER",
        "PUBLIC_BASE_URL",
        "CORS_ORIGINS",
        "RECORDINGS_BUCKET",
        "LLM_FAST_MODEL",
        "LLM_SMART_MODEL",
        "TWILIO_ACCOUNT_SID",
        "TWILIO_AUTH_TOKEN",
        "TWILIO_CALLER_ID",
        "RELAY_TOKEN_SECRET",
        "GATEWAY_PUBLIC_WSS",
    ):
        assert name in message
    assert "short-sensitive-pepper" not in message
    for removed in ("CLERK", "GEMINI", "ANTHROPIC", "R2_"):
        assert removed not in message


def test_valid_production_settings_need_no_twilio_or_models_for_fake_llm():
    settings = Settings(_env_file=None, **VALID_PRODUCTION)
    assert settings.environment == "production"
    without_models = {
        key: value
        for key, value in VALID_PRODUCTION.items()
        if key not in ("llm_fast_model", "llm_smart_model")
    }
    with pytest.raises(ValidationError, match="LLM_FAST_MODEL"):
        Settings(_env_file=None, **without_models)
    Settings(_env_file=None, llm_provider="fake", **without_models)


@pytest.mark.parametrize(
    ("field", "value", "name"),
    [
        ("auth_issuer", "http://auth.example.com", "AUTH_ISSUER"),
        ("auth_issuer", "https://localhost", "AUTH_ISSUER"),
        ("public_base_url", "http://api.example.com", "PUBLIC_BASE_URL"),
        ("cors_origins", ["http://web.example.com"], "CORS_ORIGINS"),
        ("recordings_bucket", "", "RECORDINGS_BUCKET"),
        ("api_key_pepper", "too-short", "API_KEY_PEPPER"),
    ],
)
def test_each_production_requirement_is_enforced(field, value, name):
    with pytest.raises(ValidationError, match=name):
        Settings(_env_file=None, **(VALID_PRODUCTION | {field: value}))


def test_production_requires_tls_database_url():
    with pytest.raises(ValidationError, match="sslmode"):
        Settings(_env_file=None, **(VALID_PRODUCTION | {"database_url": "postgresql://u:p@h/db"}))


def test_db_secret_builds_an_encoded_tls_database_url():
    settings = Settings(_env_file=None, db_secret=json.dumps(SECRET))
    url = make_url(settings.database_url)
    assert url.drivername == "postgresql+asyncpg"
    assert (url.username, url.password) == ("heckle_admin", "p@ss/w:rd#1")
    assert (url.host, url.port, url.database) == ("db.example.internal", 5432, "heckle")
    assert url.query == {"sslmode": "require"}
    assert "p@ss" not in settings.database_url
    assert settings.migration_database_url == settings.database_url
    Settings(_env_file=None, **(VALID_PRODUCTION | {"database_url": settings.database_url}))


def test_db_secret_defaults_port_and_yields_to_database_url():
    without_port = {key: value for key, value in SECRET.items() if key != "port"}
    assert (
        make_url(Settings(_env_file=None, db_secret=json.dumps(without_port)).database_url).port
        == 5432
    )
    explicit = Settings(
        _env_file=None,
        db_secret=json.dumps(SECRET),
        database_url="postgresql://explicit:pw@elsewhere/other",
        migration_database_url="postgresql://migrator:pw@elsewhere/other",
    )
    assert make_url(explicit.database_url).host == "elsewhere"
    assert make_url(explicit.migration_database_url).username == "migrator"


def test_db_secret_must_be_an_rds_secret():
    with pytest.raises(ValidationError, match="DB_SECRET"):
        Settings(_env_file=None, db_secret='{"username": "only"}')
    with pytest.raises(ValidationError, match="DB_SECRET"):
        Settings(_env_file=None, db_secret="not json")


def test_db_secret_reads_the_environment(monkeypatch):
    monkeypatch.setenv("DB_SECRET", json.dumps(SECRET))
    assert make_url(Settings().database_url).host == "db.example.internal"
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@explicit/db")
    assert make_url(Settings().database_url).host == "explicit"


@pytest.mark.parametrize("scheme", ["postgres", "postgresql", "postgresql+asyncpg"])
def test_database_url_scheme_is_normalised(scheme):
    settings = Settings(
        database_url=scheme + "://user:p%40ss@db.example.com/heckle?sslmode=require"
    )
    url = make_url(settings.database_url)
    assert url.drivername == "postgresql+asyncpg"
    assert url.password == "p@ss"


async def test_engine_passes_sslmode_to_the_driver():
    engine = database_engine("postgresql+asyncpg://u:p@db.example.com/heckle?sslmode=require")

    @event.listens_for(engine.sync_engine, "do_connect")
    def check_driver_arguments(dialect, record, args, kwargs):
        assert "sslmode" not in kwargs and kwargs["ssl"] == "require"
        raise RuntimeError("driver options checked")

    try:
        with pytest.raises(RuntimeError, match="driver options checked"):
            async with engine.connect():
                pytest.fail("The driver connection should have been intercepted")
    finally:
        await engine.dispose()


@pytest.mark.parametrize(
    ("role", "expected"),
    [
        (
            [],
            [
                "uvicorn",
                "heckle.api.main:create_app",
                "--factory",
                "--host",
                "0.0.0.0",
                "--port",
                "9123",
                "--proxy-headers",
            ],
        ),
        (["worker-dial"], ["heckle.workers.worker", "dial"]),
        (["worker-analysis"], ["heckle.workers.worker", "analysis"]),
        (["migrate"], ["alembic", "upgrade", "head"]),
        (["unknown"], None),
        (["api", "extra"], None),
    ],
)
def test_entrypoint_roles(role, expected, monkeypatch):
    commands = []
    monkeypatch.setenv("MIGRATE_ON_START", "false")
    monkeypatch.setattr(os, "execv", lambda path, args: commands.append((path, args)))
    monkeypatch.setenv("PORT", "9123")
    if expected is None:
        with pytest.raises(SystemExit) as error:
            entrypoint(role)
        assert error.value.code == 2
        assert not commands
    else:
        entrypoint(role)
        assert commands == [(sys.executable, [sys.executable, "-m", *expected])]


def test_api_role_migrates_first_when_requested(monkeypatch):
    calls = []

    async def fake_migrate(settings):
        calls.append("migrate")

    monkeypatch.setattr("heckle.tools.entrypoint.migrate_with_lock", fake_migrate)
    monkeypatch.setattr(os, "execv", lambda path, args: calls.append("serve"))
    monkeypatch.setenv("MIGRATE_ON_START", "true")
    entrypoint(["worker-dial"])
    assert calls == ["serve"]
    calls.clear()
    entrypoint(["api"])
    assert calls == ["migrate", "serve"]


async def test_migrations_hold_an_advisory_lock_and_never_overlap():
    settings = Settings(_env_file=None)
    active, overlaps, locked_while_running = [], [], []

    def holds_lock() -> bool:
        async def probe():
            engine = database_engine(settings.database_url, migrations=True)
            try:
                async with engine.connect() as connection:
                    return await connection.scalar(
                        text("SELECT pg_try_advisory_lock(:key)"), {"key": MIGRATION_LOCK_KEY}
                    )
            finally:
                await engine.dispose()

        return not asyncio.run(probe())

    def runner():
        overlaps.append(len(active))
        active.append(1)
        locked_while_running.append(holds_lock())
        time.sleep(0.2)
        active.pop()

    await asyncio.gather(migrate_with_lock(settings, runner), migrate_with_lock(settings, runner))
    assert overlaps == [0, 0]
    assert locked_while_running == [True, True]
    seen = []
    await migrate_with_lock(settings, lambda: seen.append(holds_lock()))
    assert seen == [True]
    assert not await asyncio.to_thread(holds_lock)


@pytest.mark.parametrize("token_kind", [None, "jwt", "api-key"])
async def test_smoke_against_test_app(api, token_kind):
    client, headers, _, settings = api
    token = None
    if token_kind is None:
        settings.twilio_auth_token = SecretStr("")
    elif token_kind == "jwt":
        token = headers()["Authorization"].removeprefix("Bearer ")
    elif token_kind == "api-key":
        settings.api_key_pepper = SecretStr("synthetic-pepper")
        admin = headers(pla="o:team", fea="o:ci_gate")
        response = await client.post("/workspace/api-keys", headers=admin, json={"name": "Smoke"})
        assert response.status_code == 201
        token = response.json()["key"]
    assert await smoke(client, settings.cors_origins[0], token) == 0


async def test_smoke_reports_bad_origin_and_invalid_token(api, capsys):
    client, _, _, _ = api
    assert await smoke(client, WEB, "invalid-secret-token") == 1
    message = capsys.readouterr().err
    assert "CORS preflight" in message and "getWorkspace" in message
    assert "invalid-secret-token" not in message


async def test_smoke_reports_failed_readiness_openapi_and_callback(api, monkeypatch, capsys):
    client, _, _, settings = api
    request = client.request

    async def broken_request(method, url, **kwargs):
        if url == "/health/ready":
            raise httpx.ConnectError("network unavailable")
        if url == "/openapi.json":
            return httpx.Response(200, text="not OpenAPI")
        if url == "/twilio/status":
            return httpx.Response(200)
        return await request(method, url, **kwargs)

    monkeypatch.setattr(client, "request", broken_request)
    assert await smoke(client, settings.cors_origins[0]) == 1
    message = capsys.readouterr().err
    assert all(label in message for label in ("Readiness", "OpenAPI", "Unsigned Twilio callback"))
