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

    # --- Autenticación de agentes (Fase 2) ---
    #: Pepper del hash de tokens: ``sha256(pepper + ":" + token)``.
    #: El valor por defecto es SOLO desarrollo; en producción se define por entorno.
    token_pepper: SecretStr = SecretStr("dev-only-pepper")

    # --- Rate limit por token (Fase 2) ---
    #: Máximo de llamadas a herramientas por agente dentro de la ventana.
    rate_limit_max: int = Field(default=60, ge=1)
    #: Ventana deslizante en segundos.
    rate_limit_window_seconds: float = Field(default=60.0, gt=0)

    # --- Cursores firmados de paginación (Fase 2) ---
    #: Clave HMAC-SHA256 que firma los cursores opacos de ``search_ads``.
    cursor_signing_key: SecretStr = SecretStr("dev-only-cursor-key")

    # --- Caché de taxonomía en Redis (Fase 2) ---
    #: TTL (segundos) del documento de taxonomía cacheado.
    taxonomy_cache_ttl_seconds: int = Field(default=300, ge=1)


@lru_cache
def get_settings() -> Settings:
    """Devuelve la configuración resuelta (cacheada por proceso)."""
    return Settings()
