"""Backend configuration from process environment and local dotenv files."""

from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[4]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(REPO_ROOT / ".env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = "postgresql+asyncpg://heckle:heckle@localhost:5432/heckle"
    redis_url: str = "redis://localhost:6379/0"
    anthropic_api_key: SecretStr = SecretStr("")
    llm_model: str = "claude-opus-5-5"
    clerk_issuer: str = ""
    clerk_jwks_url: str = ""
    twilio_account_sid: str = ""
    twilio_auth_token: SecretStr = SecretStr("")
    twilio_caller_id: str = ""
    public_base_url: str = "http://localhost:8000"
    gateway_public_wss: str = "wss://localhost:8001"
    r2_endpoint: str = ""
    r2_access_key_id: SecretStr = SecretStr("")
    r2_secret_access_key: SecretStr = SecretStr("")
    r2_bucket: str = "heckle-dev"
    sentry_dsn: str = ""
    cors_origins: list[str] = ["http://localhost:3000"]
