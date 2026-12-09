from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="TW_", extra="ignore")
    database_url: str = "postgresql+asyncpg://tunnelwatch:tunnelwatch@localhost/tunnelwatch"
    encryption_key_file: str = "/run/secrets/encryption_key"
    bootstrap_password_file: str = "/run/secrets/admin_password"
    bootstrap_username: str = "admin"
    public_origin: str = "http://localhost:8080"
    secure_cookies: bool = False
    poll_seconds: int = Field(default=15, ge=5, le=3600)
    max_servers: int = Field(default=8, ge=1, le=128)
    max_log_streams: int = Field(default=24, ge=1, le=512)
    max_log_bytes: int = Field(default=16384, ge=1024, le=1048576)
    log_retention_days: int = Field(default=7, ge=1, le=365)
    metric_retention_days: int = Field(default=14, ge=1, le=365)
    rollup_retention_days: int = Field(default=90, ge=1, le=3650)
    event_retention_days: int = Field(default=90, ge=1, le=3650)
    audit_retention_days: int = Field(default=365, ge=1, le=3650)
    llm_url: str = ""
    llm_model: str = ""
    llm_mode: str = "ollama"

    def secret(self, path: str) -> str:
        return Path(path).read_text().strip()


@lru_cache
def settings() -> Settings:
    return Settings()
