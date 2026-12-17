"""Backend configuration from process environment and local dotenv files."""

import json
from decimal import Decimal
from ipaddress import ip_address
from pathlib import Path
from typing import Annotated, Any, Literal, Self
from urllib.parse import quote, urlsplit

from pydantic import (
    AliasChoices,
    BaseModel,
    Field,
    NonNegativeInt,
    PositiveInt,
    SecretStr,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

REPO_ROOT = Path(__file__).resolve().parents[4]


def public_url(value: str, scheme: str, *, origin: bool = False) -> bool:
    try:
        url = urlsplit(value)
        host = (url.hostname or "").rstrip(".")
        if (
            url.scheme != scheme
            or not host
            or url.username is not None
            or url.query
            or url.fragment
            or url.port == 0
            or any(character.isspace() for character in value)
            or host == "localhost"
            or host.endswith(".localhost")
            or (origin and url.path)
        ):
            return False
    except ValueError:
        return False
    try:
        address = ip_address(host)
    except ValueError:
        return True
    return not (address.is_loopback or address.is_unspecified)


def database_url_from_secret(secret: str) -> str:
    """Build an asyncpg URL from the JSON of an RDS-generated Secrets Manager secret."""
    try:
        data = json.loads(secret)
        user, password, host, dbname = (
            str(data[key]) for key in ("username", "password", "host", "dbname")
        )
        port = int(data.get("port") or 5432)
    except (ValueError, KeyError, TypeError) as exc:
        raise ValueError("DB_SECRET must be the JSON of an RDS secret") from exc
    return (
        f"postgresql+asyncpg://{quote(user, safe='')}:{quote(password, safe='')}"
        f"@{host}:{port}/{quote(dbname, safe='')}?sslmode=require"
    )


class TokenPrice(BaseModel):
    input: Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]
    output: Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(REPO_ROOT / ".env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        hide_input_in_errors=True,
    )

    database_url: str = "postgresql+asyncpg://heckle:heckle@localhost:5432/heckle"
    migration_database_url: str = ""
    redis_url: str = "redis://localhost:6379/0"
    redis_key_prefix: str = ""
    # JSON of an RDS-generated secret; used when DATABASE_URL is not set.
    db_secret: SecretStr = SecretStr("")
    migrate_on_start: bool = False
    aws_region: str = "ap-southeast-2"
    # openai: any provider with an OpenAI-compatible API, reached at LLM_BASE_URL with LLM_API_KEY.
    llm_provider: Literal["bedrock", "openai", "fake"] = "bedrock"
    llm_base_url: str = ""
    llm_api_key: SecretStr = SecretStr("")
    # Model ids live in deploy configuration only, never in code.
    llm_fast_model: str = ""
    llm_smart_model: str = ""
    # Extra JSON request fields for the openai provider, e.g. {"reasoning_effort": "low"}.
    llm_fast_options: dict[str, Any] = Field(default_factory=dict)
    llm_smart_options: dict[str, Any] = Field(default_factory=dict)
    llm_timeout_seconds: PositiveInt = 30
    llm_prices_per_million: dict[Literal["fast", "smart"], TokenPrice] = Field(default_factory=dict)
    # Amplify Gen 3 backend URL: JWT issuer and audience, JWKS at {auth_issuer}/auth/jwks.
    auth_issuer: str = ""
    auth_clock_skew_seconds: int = 5
    # Plan of workspaces that never had one set (no billing provider).
    billing_default_plan: Literal["free", "pro", "team"] = "free"
    api_key_pepper: SecretStr = SecretStr("")
    environment: str = "production"
    telephony_mode: Literal["simulated", "twilio"] = "simulated"
    global_calls_per_second: PositiveInt = 1
    target_concurrent_calls: PositiveInt = 3
    twilio_account_sid: str = ""
    twilio_auth_token: SecretStr = SecretStr("")
    twilio_caller_id: str = ""
    twilio_machine_detection: Literal["Enable", "DetectMessageEnd"] = "Enable"
    twilio_smoke_workspace_id: str = ""
    twilio_smoke_agent_version_id: str = ""
    twilio_smoke_scenario_id: str = ""
    relay_token_secret: SecretStr = SecretStr("")
    free_concurrent_calls: PositiveInt = 5
    estimated_cents_per_minute: PositiveInt = 25
    telephony_price_per_minute_cents: Annotated[
        NonNegativeInt,
        Field(
            validation_alias=AliasChoices(
                "telephony_price_per_minute_cents",
                "telephony_cents_per_minute",
            ),
        ),
    ] = 25
    public_base_url: str = "http://localhost:8000"
    public_web_url: str = "http://localhost:3000"
    gateway_public_wss: str = "wss://localhost:8001"
    recordings_bucket: str = ""
    recordings_dir: Path = Path("recordings")
    recording_wait_seconds: Annotated[int, Field(ge=1, le=120)] = 45
    pii_redaction: Literal["off", "regex", "llm"] = "regex"
    pii_keep_original: bool = False
    retention_free_days: PositiveInt = 7
    retention_pro_days: PositiveInt = 30
    retention_team_days: PositiveInt = 90
    sentry_dsn: str = ""
    cors_origins: list[str] = ["http://localhost:3000"]

    @field_validator("database_url", "migration_database_url")
    @classmethod
    def normalize_database_url(cls, value: str) -> str:
        scheme, separator, remainder = value.partition("://")
        return (
            f"postgresql+asyncpg{separator}{remainder}"
            if scheme in {"postgres", "postgresql"}
            else value
        )

    @model_validator(mode="after")
    def validate_deployment(self) -> Self:
        production = self.environment == "production"
        problems = []
        secret = self.db_secret.get_secret_value().strip()
        if secret and "database_url" not in self.model_fields_set:
            try:
                self.database_url = database_url_from_secret(secret)
            except ValueError as exc:
                problems.append(str(exc))
            else:
                if not self.migration_database_url:
                    self.migration_database_url = self.database_url
        for name, value in (
            ("DATABASE_URL", self.database_url),
            ("MIGRATION_DATABASE_URL", self.migration_database_url),
        ):
            if not value and name == "MIGRATION_DATABASE_URL":
                continue
            try:
                url = make_url(value)
            except (ArgumentError, ValueError):
                problems.append(f"{name} must be a PostgreSQL URL")
                continue
            if url.drivername != "postgresql+asyncpg":
                problems.append(f"{name} must be a PostgreSQL URL")
            elif production and url.query.get("sslmode") not in (
                "require",
                "verify-ca",
                "verify-full",
            ):
                problems.append(f"{name} must include sslmode=require, verify-ca, or verify-full")

        if production:
            problems.extend(self.production_problems())
        if problems:
            raise ValueError("Invalid deployment settings: " + "; ".join(problems))
        return self

    def production_problems(self) -> list[str]:
        problems = []
        for name, value in (
            ("AUTH_ISSUER", self.auth_issuer),
            ("PUBLIC_BASE_URL", self.public_base_url),
        ):
            if not public_url(value, "https"):
                problems.append(f"{name} must be a public HTTPS URL")
        if not self.cors_origins or any(
            not public_url(origin, "https", origin=True) for origin in self.cors_origins
        ):
            problems.append("CORS_ORIGINS must list public HTTPS origins without localhost")
        if len(self.api_key_pepper.get_secret_value().strip().encode()) < 32:
            problems.append("API_KEY_PEPPER must be at least 32 bytes")

        required = {"RECORDINGS_BUCKET": self.recordings_bucket}
        if self.llm_provider == "openai" and not public_url(self.llm_base_url, "https"):
            problems.append("LLM_BASE_URL must be a public HTTPS URL")
        if self.llm_provider == "openai":
            required["LLM_API_KEY"] = self.llm_api_key.get_secret_value()
        if self.llm_provider != "fake":
            required.update(
                LLM_FAST_MODEL=self.llm_fast_model, LLM_SMART_MODEL=self.llm_smart_model
            )
        if self.telephony_mode == "twilio":
            required.update(
                TWILIO_ACCOUNT_SID=self.twilio_account_sid,
                TWILIO_AUTH_TOKEN=self.twilio_auth_token.get_secret_value(),
                TWILIO_CALLER_ID=self.twilio_caller_id,
            )
            if len(self.relay_token_secret.get_secret_value().strip().encode()) < 32:
                problems.append("RELAY_TOKEN_SECRET must be at least 32 bytes")
            if not public_url(self.gateway_public_wss, "wss"):
                problems.append("GATEWAY_PUBLIC_WSS must be a public WSS URL")
        problems.extend(
            f"{name} is required" for name, value in required.items() if not value.strip()
        )
        return problems

    def retention_days(self, plan: str, override: int | None = None) -> int:
        maximum = {
            "free": self.retention_free_days,
            "pro": self.retention_pro_days,
            "team": self.retention_team_days,
        }.get(plan, self.retention_free_days)
        return maximum if override is None else min(maximum, override)
