"""Backend configuration from process environment and local dotenv files."""

import base64
from decimal import Decimal
from ipaddress import ip_address
from pathlib import Path
from typing import Annotated, Literal, Self
from urllib.parse import urlsplit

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

from heckle.core.database import is_neon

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
    anthropic_api_key: SecretStr = SecretStr("")
    gemini_api_key: SecretStr = SecretStr("")
    llm_provider: Literal["gemini", "anthropic", "fake"] = "gemini"
    llm_fast_model: str = "gemini-flash-latest"
    llm_smart_model: str = "gemini-pro-latest"
    llm_timeout_seconds: PositiveInt = 30
    llm_prices_per_million: dict[Literal["fast", "smart"], TokenPrice] = Field(default_factory=dict)
    clerk_issuer: str = ""
    clerk_audience: str = ""
    clerk_clock_skew_seconds: int = 5
    # Plan used when a session token carries no Clerk Billing `pla` claim (billing not set up yet).
    billing_default_plan: Literal["free", "pro", "team"] = "free"
    clerk_jwks_url: str = ""
    clerk_webhook_secret: SecretStr = SecretStr("")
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
    r2_endpoint: str = ""
    r2_access_key_id: SecretStr = SecretStr("")
    r2_secret_access_key: SecretStr = SecretStr("")
    r2_bucket: str = "heckle-dev"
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
            elif (production or is_neon(url)) and url.query.get("sslmode") not in (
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
            ("CLERK_ISSUER", self.clerk_issuer),
            ("CLERK_JWKS_URL", self.clerk_jwks_url),
            ("PUBLIC_BASE_URL", self.public_base_url),
            ("R2_ENDPOINT", self.r2_endpoint),
        ):
            if not public_url(value, "https"):
                problems.append(f"{name} must be a public HTTPS URL")
        if not self.cors_origins or any(
            not public_url(origin, "https", origin=True) for origin in self.cors_origins
        ):
            problems.append("CORS_ORIGINS must list public HTTPS origins without localhost")
        webhook_secret = self.clerk_webhook_secret.get_secret_value()
        try:
            webhook_key = base64.b64decode(webhook_secret.removeprefix("whsec_"), validate=True)
        except ValueError:
            webhook_key = b""
        if not webhook_secret.startswith("whsec_") or len(webhook_key) < 16:
            problems.append("CLERK_WEBHOOK_SECRET must be the Clerk webhook signing secret")
        if len(self.api_key_pepper.get_secret_value().strip().encode()) < 32:
            problems.append("API_KEY_PEPPER must be at least 32 bytes")

        required = {
            "R2_BUCKET": self.r2_bucket if "r2_bucket" in self.model_fields_set else "",
            "R2_ACCESS_KEY_ID": self.r2_access_key_id.get_secret_value(),
            "R2_SECRET_ACCESS_KEY": self.r2_secret_access_key.get_secret_value(),
        }
        if self.telephony_mode == "twilio":
            required.update(
                TWILIO_ACCOUNT_SID=self.twilio_account_sid,
                TWILIO_AUTH_TOKEN=self.twilio_auth_token.get_secret_value(),
                TWILIO_CALLER_ID=self.twilio_caller_id,
            )
            if self.llm_provider == "gemini":
                required["GEMINI_API_KEY"] = self.gemini_api_key.get_secret_value()
            elif self.llm_provider == "anthropic":
                required["ANTHROPIC_API_KEY"] = self.anthropic_api_key.get_secret_value()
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
