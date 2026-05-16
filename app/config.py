from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="WECHAT_AUTO_",
        env_file=BASE_DIR / ".env",
        extra="ignore",
    )

    app_name: str = "Wechat Auto Publish"
    database_url: str = Field(default=f"sqlite:///{BASE_DIR / 'data' / 'app.db'}")
    timezone: str = "Asia/Shanghai"
    wechat_api_base_url: str = "https://api.weixin.qq.com"
    token_expire_early_seconds: int = 300
    http_timeout_seconds: float = 30.0
    http_trust_env: bool = False
    http_retry_max_attempts: int = 3
    http_retry_backoff_seconds: float = 0.5
    api_token: str | None = None
    sqlite_journal_mode: str = "WAL"
    sqlite_busy_timeout_ms: int = 5000
    scheduler_enabled: bool = True
    status_poll_interval_minutes: int = 10
    auto_publish_tick_seconds: int = 60
    locked_timeout_minutes: int = 30
    analytics_daily_hour: int = 8
    analytics_daily_minute: int = 30
    default_publish_time: str = "09:00"
    default_daily_publish_limit: int = 1
    codex_cli_path: str = "codex"
    codex_timeout_seconds: int = 900
    codex_model: str | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
