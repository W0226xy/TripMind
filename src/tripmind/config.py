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
    tools_mode: str = "real"
    amap_api_key: str | None = None
    tavily_api_key: str | None = None
    amap_mcp_enabled: bool = True
    tavily_mcp_enabled: bool = True
    amap_mcp_url: str = 'https://mcp.amap.com/mcp'
    tavily_mcp_url: str = 'https://mcp.tavily.com/mcp/'
    amap_mcp_transport: str = 'streamable_http'
    tavily_mcp_transport: str = 'streamable_http'

    @field_validator('amap_mcp_transport','tavily_mcp_transport')
    @classmethod
    def valid_transport(cls,value):
        if value not in {'streamable_http','sse'}: raise ValueError('unsupported MCP transport')
        return value
    tool_timeout_seconds: float = 8
    tool_round_timeout_seconds: float = 45
    tool_cache_capacity: int = 128
    place_ttl_seconds: float = 3600
    route_ttl_seconds: float = 120
    weather_ttl_seconds: float = 300
    search_ttl_seconds: float = 600

    @field_validator("tools_mode")
    @classmethod
    def valid_tools_mode(cls, value):
        if value not in {"real", "mock"}: raise ValueError("tools_mode must be real or mock")
        return value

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
