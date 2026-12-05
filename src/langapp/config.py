from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    test_database_url: str | None = None

    @field_validator("database_url", "test_database_url")
    @classmethod
    def use_psycopg_driver(cls, value: str | None) -> str | None:
        if value is None:
            return None
        for prefix in ("postgres://", "postgresql://"):
            if value.startswith(prefix):
                return "postgresql+psycopg://" + value.removeprefix(prefix)
        return value

    tatoeba_base_url: str = "https://api.tatoeba.org"
    tatoeba_timeout_seconds: float = 10.0
    tatoeba_max_retries: int = 4
    tatoeba_min_interval_seconds: float = 1.0
    tatoeba_user_agent: str = "project-languages-v2/0.1 (student project)"

    supabase_url: str | None = None
    supabase_anon_key: str | None = None
    supabase_service_role_key: str | None = None
    supabase_storage_bucket: str = "mnemonics"
    signed_url_seconds: int = 3600

    openrouter_api_key: str | None = None
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    openrouter_text_model: str = "openrouter/free"
    openrouter_image_model: str = "recraft/recraft-v4.1-flash-v2:free"
    openrouter_timeout_seconds: float = 120.0
    openrouter_app_title: str = "TurtleTalk"

    mnemonic_daily_limit: int = 5

    agent_models: str = ""
    agent_daily_limit: int = 30
    agent_max_concurrent: int = 4
    agent_wait_seconds: float = 5.0
    agent_max_tokens: int = 2000
    coach_models: str = ""
    coach_max_rounds: int = 6
    admin_emails: str = ""

    azure_speech_key: str | None = None
    azure_speech_region: str | None = None
    azure_speech_timeout_seconds: float = 15.0


@lru_cache
def get_settings() -> Settings:
    return Settings()
