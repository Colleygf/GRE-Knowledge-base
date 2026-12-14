from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """应用配置。所有值可通过环境变量或 backend/.env 覆盖。"""

    app_name: str = "知因 GRE 学习助手"
    app_env: str = "dev"
    api_v1_prefix: str = "/api/v1"

    database_url: str = "postgresql+asyncpg://gre_app@127.0.0.1:55433/gre"

    session_ttl_days: int = 7
    password_min_length: int = 8
    login_fail_limit: int = 5
    login_lock_minutes: int = 15
    display_name_max_length: int = 20
    daily_limit_min: int = 1
    daily_limit_max: int = 100
    storage_dir: str = '.data/documents'
    governance_dir: str = '.data/governance'
    deletion_ledger_key: SecretStr = SecretStr('')
    ops_admin_database_url: SecretStr = SecretStr('')
    upload_max_bytes: int = 20 * 1024 * 1024
    document_parse_timeout_seconds: float = Field(default=30, ge=1, le=120)

    deepseek_api_key: SecretStr = SecretStr('')
    deepseek_model: str = Field(default='deepseek-flash', min_length=1, max_length=120)
    deepseek_timeout_seconds: float = Field(default=20, ge=1, le=30)
    deepseek_max_tokens: int = Field(default=1000, ge=256, le=2000)

    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
