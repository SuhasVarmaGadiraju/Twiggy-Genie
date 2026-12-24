from functools import lru_cache
import os
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


def _normalize_postgres_url(url: str) -> str:
    """Normalize postgres:// or postgresql:// URLs to use psycopg3 driver."""
    cleaned = url.strip()
    if cleaned.startswith("postgres://"):
        return "postgresql+psycopg://" + cleaned[len("postgres://") :]
    if cleaned.startswith("postgresql://"):
        return "postgresql+psycopg://" + cleaned[len("postgresql://") :]
    return cleaned


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env."""

    app_name: str = "Twiggy Genie"
    app_env: Literal["development", "staging", "production", "test"] = "development"
    debug: bool = True
    log_level: str = "INFO"

    backend_host: str = "127.0.0.1"
    backend_port: int = 8000
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    frontend_dist_dir: str = ""

    database_url: str = (
        "postgresql+psycopg://postgres:postgres@localhost:5432/twiggy_genie"
    )
    production_database_url: str = ""
    direct_database_url: str = ""
    db_pool_size: int = 5
    db_max_overflow: int = 10
    db_pool_recycle_seconds: int = 300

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
    mcp_internal_url: str = ""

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
        """
        Return production DB URL when APP_ENV=production, else local/dev URL.
        Never silently falls back to localhost or SQLite in production.
        """
        if self.app_env == "production":
            if not self.production_database_url.strip():
                raise RuntimeError(
                    "PRODUCTION_DATABASE_URL must be configured when APP_ENV=production."
                )
            prod_url = _normalize_postgres_url(self.production_database_url)
            lower = prod_url.lower()
            if lower.startswith("sqlite") or "localhost" in lower or "127.0.0.1" in lower:
                raise RuntimeError(
                    "PRODUCTION_DATABASE_URL cannot target SQLite, localhost, or 127.0.0.1 in production."
                )
            return prod_url
        return _normalize_postgres_url(self.database_url)

    @property
    def migration_database_url(self) -> str:
        """Return direct migration URL if configured, else active_database_url."""
        if self.app_env == "production" and self.direct_database_url.strip():
            return _normalize_postgres_url(self.direct_database_url)
        return self.active_database_url

    @property
    def effective_port(self) -> int:
        """Return Render/cloud PORT env var if set, else backend_port."""
        raw_port = os.environ.get("PORT")
        if raw_port and raw_port.isdigit():
            return int(raw_port)
        return self.backend_port

    @property
    def internal_mcp_endpoint(self) -> str:
        """
        Internal loopback MCP URL for Genie inside the container, avoiding
        unnecessary public network round trips while keeping Streamable HTTP auth.
        """
        if self.mcp_internal_url.strip():
            return self.mcp_internal_url.strip()
        if self.app_env == "production":
            return f"http://127.0.0.1:{self.effective_port}/mcp"
        return self.mcp_server_url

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
        hosts = [
            host.strip()
            for host in self.mcp_allowed_hosts.split(",")
            if host.strip()
        ]
        for local_host in ("127.0.0.1:*", "localhost:*"):
            if local_host not in hosts:
                hosts.append(local_host)
        return hosts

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
