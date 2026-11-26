from functools import lru_cache
from zoneinfo import ZoneInfo
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="TRIPMIND_", env_file=".env", extra="ignore")
    app_name: str = "TripMind 行知"
    database_url: str = "sqlite:///./tripmind.db"
    llm_mode: str = "mock"
    openai_api_key: str | None = None
    openai_base_url: str | None = None
    openai_model: str | None = None
    openai_strict_schema: bool = False
    llm_timeout_seconds: float = 90
    user_timezone: str = "Asia/Shanghai"
    max_message_length: int = 4000
    log_level: str = "INFO"

    @field_validator("llm_mode")
    @classmethod
    def valid_mode(cls, value: str) -> str:
        if value not in {"mock", "openai"}: raise ValueError("llm_mode must be mock or openai")
        return value

    @field_validator("user_timezone")
    @classmethod
    def valid_timezone(cls, value: str) -> str:
        ZoneInfo(value)
        return value

@lru_cache
def get_settings() -> Settings:
    return Settings()
