"""Typed application settings.

Fails fast at startup if a required environment variable is missing —
pydantic-settings raises a ValidationError before the app can serve traffic,
rather than surfacing a confusing failure the first time the value is used.
"""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    synthetic_execution_profile: str = "disabled"
    env: str = "development"
    port: int = 8000
    database_url: str

    identity_issuer: str | None = None
    identity_audience: str | None = None
    identity_trust_bundle_path: Path | None = None
    identity_trust_bundle_sha256: str | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()
