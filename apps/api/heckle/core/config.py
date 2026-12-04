"""Backend configuration from process environment and local dotenv files."""

from decimal import Decimal
from pathlib import Path
from typing import Annotated, Literal

from pydantic import AliasChoices, BaseModel, Field, NonNegativeInt, PositiveInt, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[4]


class TokenPrice(BaseModel):
    input: Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]
    output: Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(REPO_ROOT / ".env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = "postgresql+asyncpg://heckle:heckle@localhost:5432/heckle"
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

    def retention_days(self, plan: str, override: int | None = None) -> int:
        maximum = {
            "free": self.retention_free_days,
            "pro": self.retention_pro_days,
            "team": self.retention_team_days,
        }.get(plan, self.retention_free_days)
        return maximum if override is None else min(maximum, override)
