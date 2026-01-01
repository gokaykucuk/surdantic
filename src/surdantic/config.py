"""Configuration management for Surdantic."""

from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class SurdanticConfig(BaseSettings):
    """Configuration for the Surdantic application.

    Settings can be loaded from environment variables prefixed with SURDANTIC_.
    For example: SURDANTIC_SURREAL_URL=ws://localhost:8000/rpc
    """

    model_config = SettingsConfigDict(
        env_prefix="SURDANTIC_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # SurrealDB connection
    surreal_url: str = Field(
        default="ws://localhost:8000/rpc",
        description="SurrealDB WebSocket URL",
    )
    surreal_namespace: str = Field(
        default="default",
        description="SurrealDB namespace",
    )
    surreal_database: str = Field(
        default="default",
        description="SurrealDB database name",
    )
    surreal_user: str = Field(
        default="root",
        description="SurrealDB username",
    )
    surreal_password: str = Field(
        default="root",
        description="SurrealDB password",
    )

    # Server settings
    host: str = Field(
        default="0.0.0.0",
        description="Server host",
    )
    port: int = Field(
        default=8000,
        description="Server port",
    )
    debug: bool = Field(
        default=False,
        description="Enable debug mode",
    )
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = Field(
        default="INFO",
        description="Logging level",
    )

    # JWT Authentication
    jwt_secret: str = Field(
        default="change-me-in-production",
        description="Secret key for JWT signing",
    )
    jwt_algorithm: str = Field(
        default="HS256",
        description="JWT signing algorithm",
    )
    jwt_expiry: int = Field(
        default=3600,
        description="JWT token expiry in seconds (1 hour default)",
    )
    jwt_refresh_expiry: int = Field(
        default=604800,
        description="JWT refresh token expiry in seconds (7 days default)",
    )

    # Worker settings
    worker_concurrency: int = Field(
        default=4,
        description="Number of concurrent workers",
    )
    worker_queues: list[str] = Field(
        default=["default"],
        description="List of queues to process",
    )
    worker_poll_interval: float = Field(
        default=1.0,
        description="Polling interval in seconds for job queue",
    )

    # Feature flags
    enable_history: bool = Field(
        default=True,
        description="Enable history tracking for models",
    )
    enable_soft_delete: bool = Field(
        default=False,
        description="Enable soft delete by default",
    )
    enable_swagger: bool = Field(
        default=True,
        description="Enable Swagger/OpenAPI documentation",
    )

    # CORS settings
    cors_origins: list[str] = Field(
        default=["*"],
        description="Allowed CORS origins",
    )
    cors_allow_credentials: bool = Field(
        default=True,
        description="Allow credentials in CORS requests",
    )

    # Pagination defaults
    default_page_size: int = Field(
        default=20,
        description="Default page size for list endpoints",
    )
    max_page_size: int = Field(
        default=100,
        description="Maximum page size for list endpoints",
    )

    @classmethod
    def from_env(cls) -> "SurdanticConfig":
        """Load configuration from environment variables."""
        return cls()
