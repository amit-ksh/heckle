import os
import ssl
import sys

import httpx
import pytest
from pydantic import SecretStr, ValidationError
from sqlalchemy import event
from sqlalchemy.engine import make_url
from test_api import api as api
from test_data_model import isolated_db as isolated_db
from test_data_model import sessions as sessions

from heckle.core.config import Settings
from heckle.core.database import database_engine
from heckle.tools.entrypoint import main as entrypoint
from heckle.tools.smoke import smoke

NEON = "postgresql://user:p%40ss@ep-app-pooler.region.aws.neon.tech/heckle"
WEB = "https://app.example.com"


def test_production_reports_all_invalid_settings_without_leaking_secrets():
    with pytest.raises(ValidationError) as error:
        Settings(
            _env_file=None,
            environment="production",
            database_url=NEON + "?sslmode=disable",
            clerk_issuer="http://clerk.example.com",
            api_key_pepper="short-sensitive-pepper",
            cors_origins=[WEB, "https://sub.localhost:3000"],
            telephony_mode="twilio",
        )
    message = str(error.value)
    for name in (
        "DATABASE_URL",
        "CLERK_ISSUER",
        "CLERK_JWKS_URL",
        "CLERK_WEBHOOK_SECRET",
        "API_KEY_PEPPER",
        "PUBLIC_BASE_URL",
        "CORS_ORIGINS",
        "TWILIO_ACCOUNT_SID",
        "TWILIO_AUTH_TOKEN",
        "TWILIO_CALLER_ID",
        "RELAY_TOKEN_SECRET",
        "GATEWAY_PUBLIC_WSS",
        "GEMINI_API_KEY",
        "R2_ENDPOINT",
        "R2_BUCKET",
        "R2_ACCESS_KEY_ID",
        "R2_SECRET_ACCESS_KEY",
    ):
        assert name in message
    assert "short-sensitive-pepper" not in message


def test_valid_production_settings_do_not_require_twilio_in_simulated_mode():
    settings = Settings(
        _env_file=None,
        environment="production",
        database_url=NEON + "?sslmode=require",
        clerk_issuer="https://clerk.example.com",
        clerk_jwks_url="https://clerk.example.com/.well-known/jwks.json",
        clerk_webhook_secret="whsec_c3ludGhldGljLXdlYmhvb2stc2VjcmV0",
        api_key_pepper="abcdefghijklmnopqrstuvwxyz0123456789",
        public_base_url="https://api.example.com",
        cors_origins=[WEB],
        telephony_mode="simulated",
        r2_endpoint="https://account.r2.cloudflarestorage.com",
        r2_bucket="heckle-recordings",
        r2_access_key_id="synthetic-key-id",
        r2_secret_access_key="synthetic-secret-key",
    )
    assert settings.environment == "production"


@pytest.mark.parametrize("scheme", ["postgres", "postgresql", "postgresql+asyncpg"])
async def test_neon_pooled_url_uses_tls_and_small_uncached_pool(scheme):
    connection_url = scheme + "://" + NEON.split("://", 1)[1]
    settings = Settings(database_url=connection_url + "?sslmode=require&channel_binding=require")
    url = make_url(settings.database_url)
    assert url.drivername == "postgresql+asyncpg"
    assert url.password == "p@ss"
    engine = database_engine(settings.database_url)

    @event.listens_for(engine.sync_engine, "do_connect")
    def check_driver_arguments(dialect, record, args, kwargs):
        assert "sslmode" not in kwargs and "channel_binding" not in kwargs
        assert kwargs["ssl"].check_hostname
        assert kwargs["ssl"].verify_mode == ssl.CERT_REQUIRED
        assert kwargs["prepared_statement_cache_size"] == 0
        assert kwargs["statement_cache_size"] == 0
        raise RuntimeError("driver options checked")

    try:
        assert engine.pool.size() == 3
        with pytest.raises(RuntimeError, match="driver options checked"):
            async with engine.connect():
                pytest.fail("The driver connection should have been intercepted")
    finally:
        await engine.dispose()


def test_neon_url_requires_sslmode():
    with pytest.raises(ValidationError, match="sslmode"):
        Settings(database_url=NEON)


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


@pytest.mark.parametrize("token_kind", [None, "clerk", "api-key"])
async def test_smoke_against_test_app(api, token_kind):
    client, headers, _, settings = api
    token = None
    if token_kind is None:
        settings.twilio_auth_token = SecretStr("")
    elif token_kind == "clerk":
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
