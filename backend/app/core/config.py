from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env."""

    app_name: str = "Twiggy Genie"
    app_env: Literal["development", "staging", "production", "test"] = "development"
    debug: bool = True
    log_level: str = "INFO"

    backend_host: str = "127.0.0.1"
    backend_port: int = 8000
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    database_url: str = (
        "postgresql+psycopg://postgres:postgres@localhost:5432/twiggy_genie"
    )
    production_database_url: str = ""

    dataset_dir: str = "./twiggy_genie_v1"

    jwt_secret_key: str = ""
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 1440

    eta_speed_kmph: float = 24.0
    eta_fallback_distance_km: float = 4.0
    max_cart_item_quantity: int = 50

    order_confirmation_ttl_seconds: int = 300
    high_value_order_threshold: int = 2000
    order_sim_step_seconds: int = 5

    mcp_allowed_hosts: str = "127.0.0.1:*,localhost:*,[::1]:*"
    mcp_allowed_origins: str = "http://127.0.0.1:*,http://localhost:*,http://[::1]:*"
    mcp_server_url: str = "http://127.0.0.1:8000/mcp"

    llm_provider: Literal["gemini", "groq"] = "gemini"
    llm_model: str = "gemini-3.5-flash-lite"
    gemini_api_key: str = ""
    groq_api_key: str = ""
    agent_max_tool_calls: int = 8
    agent_request_timeout_seconds: float = 30.0
    agent_history_message_limit: int = 20

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def active_database_url(self) -> str:
        """Return production DB URL when running in production, else local/dev URL."""
        if self.app_env == "production" and self.production_database_url:
            return self.production_database_url
        return self.database_url

    @property
    def cors_origin_list(self) -> list[str]:
        """Parse comma-separated CORS origins into a clean list."""
        return [
            origin.strip()
            for origin in self.cors_origins.split(",")
            if origin.strip()
        ]

    @property
    def mcp_allowed_host_list(self) -> list[str]:
        """Parse comma-separated allowed Host headers for MCP DNS rebinding protection."""
        return [
            host.strip()
            for host in self.mcp_allowed_hosts.split(",")
            if host.strip()
        ]

    @property
    def mcp_allowed_origin_list(self) -> list[str]:
        """Parse comma-separated allowed Origin headers for MCP Streamable HTTP."""
        origins = [
            origin.strip()
            for origin in self.mcp_allowed_origins.split(",")
            if origin.strip()
        ]
        for cors_origin in self.cors_origin_list:
            if cors_origin not in origins:
                origins.append(cors_origin)
        return origins


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
