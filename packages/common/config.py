from functools import lru_cache
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    app_name: str = "openJobsPredator"
    app_base_url: str = "http://localhost:18000"
    web_base_url: str = "http://localhost:15173"

    database_url: str = "sqlite+aiosqlite:///./data/sqlite/app.db"

    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/0"
    celery_result_backend: str = "redis://localhost:6379/1"

    jwt_secret_key: str = "change-me"
    jwt_access_ttl_seconds: int = 900
    jwt_refresh_ttl_seconds: int = 604_800

    master_kek_base64: str = ""

    attachment_dir: str = "./data/attachments"
    sqlite_dir: str = "./data/sqlite"

    bootstrap_admin_username: str = "admin"
    bootstrap_admin_password: str = "admin123"
    bootstrap_admin_email: str = "admin@example.local"
    bootstrap_force_password_reset: bool = True

    openai_api_key: str = ""
    anthropic_api_key: str = ""
    gemini_api_key: str = ""
    doubao_api_key: str = ""
    qwen_api_key: str = ""

    playwright_headless: bool = True
    rpa_user_agent: str = "Mozilla/5.0"
    rpa_think_ms_min: int = 800
    rpa_think_ms_max: int = 2500

    tesseract_cmd: str = "tesseract"
    tesseract_langs: str = "eng+chi_sim"

    log_level: str = "INFO"
    log_format: str = "json"


@lru_cache
def get_settings() -> Settings:
    return Settings()
