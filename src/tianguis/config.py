"""Configuración de tianguis, cargada desde variables de entorno (12-factor).

Todas las variables usan el prefijo ``TIANGUIS_`` y pueden definirse en un
archivo ``.env`` (ver ``.env.example``). Ningún secreto se escribe en el código:
los valores por defecto son solo para desarrollo local.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

#: DSN por defecto de desarrollo: apunta a PgBouncer (puerto 6432 del compose).
DEFAULT_DATABASE_URL = "postgresql+asyncpg://tianguis:tianguis@localhost:6432/tianguis"
#: DSN por defecto de desarrollo para Redis.
DEFAULT_REDIS_URL = "redis://localhost:6379/0"

Environment = Literal["dev", "test", "staging", "production"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]


class Settings(BaseSettings):
    """Configuración validada de la aplicación."""

    model_config = SettingsConfigDict(
        env_prefix="TIANGUIS_",
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "tianguis"
    environment: Environment = "dev"
    log_level: LogLevel = "INFO"

    database_url: SecretStr = SecretStr(DEFAULT_DATABASE_URL)
    redis_url: SecretStr = SecretStr(DEFAULT_REDIS_URL)

    mcp_host: str = "127.0.0.1"
    mcp_port: int = Field(default=8000, ge=1, le=65535)
    mcp_stateless_http: bool = True
    mcp_json_response: bool = True


@lru_cache
def get_settings() -> Settings:
    """Devuelve la configuración resuelta (cacheada por proceso)."""
    return Settings()
