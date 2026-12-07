"""Configuración de tianguis, cargada desde variables de entorno (12-factor).

Todas las variables usan el prefijo ``TIANGUIS_`` y pueden definirse en un
archivo ``.env`` (ver ``.env.example``). Ningún secreto se escribe en el código:
los valores por defecto son solo para desarrollo local y pruebas; en
``staging`` y ``production`` se exige que todos los secretos vengan del entorno,
no usen valores de ejemplo (``dev-only-*``, ``cambia-*``) y midan al menos
32 caracteres (hallazgo F-02).
"""

from __future__ import annotations

from functools import lru_cache
from typing import Final, Literal

from pydantic import Field, SecretStr, ValidationError, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

#: DSN por defecto de desarrollo: apunta a PgBouncer (puerto 6432 del compose).
DEFAULT_DATABASE_URL = "postgresql+asyncpg://tianguis:tianguis@localhost:6432/tianguis"
#: DSN por defecto de desarrollo para Redis.
DEFAULT_REDIS_URL = "redis://localhost:6379/0"

#: Entornos en los que los secretos son obligatorios y estrictos (F-02).
STRICT_ENVIRONMENTS: Final[frozenset[str]] = frozenset({"staging", "production"})
#: Longitud mínima exigida a cada secreto en ``staging`` y ``production``.
MIN_SECRET_LENGTH: Final[int] = 32
#: Prefijos reservados a valores de desarrollo o ejemplo (rechazados en prod/staging).
PLACEHOLDER_SECRET_PREFIXES: Final[tuple[str, ...]] = ("dev-only-", "cambia-")
#: Valores por defecto de desarrollo que jamás pueden usarse en prod/staging.
DEFAULT_SECRET_VALUES: Final[frozenset[str]] = frozenset(
    {
        "dev-only-pepper",
        "dev-only-cursor-key",
        "dev-only-jev-api-key",
        "dev-only-deepseek-api-key",
    }
)
#: Campos de secretos obligatorios en ``staging`` y ``production``.
REQUIRED_SECRET_FIELDS: Final[tuple[str, ...]] = (
    "token_pepper",
    "cursor_signing_key",
    "jev_api_key",
    "deepseek_api_key",
)

Environment = Literal["dev", "test", "staging", "production"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]


def _secret_violation_reason(raw_value: str) -> str | None:
    """Devuelve la causa del rechazo de un secreto o ``None`` si cumple F-02.

    Nunca incluye ``raw_value`` ni fragmentos suyos en el mensaje devuelto.
    """
    stripped = raw_value.strip()
    if not stripped:
        return "must not be empty"
    lowered = stripped.lower()
    if raw_value in DEFAULT_SECRET_VALUES or any(
        lowered.startswith(prefix) for prefix in PLACEHOLDER_SECRET_PREFIXES
    ):
        return "must not use a default or example placeholder"
    if len(raw_value) < MIN_SECRET_LENGTH:
        return f"must be at least {MIN_SECRET_LENGTH} characters long"
    return None


def format_settings_error(exc: ValidationError) -> str:
    """Formatea un ``ValidationError`` de ``Settings`` sin valores de entrada ni secretos."""
    lines = ["invalid configuration:"]
    for error in exc.errors(include_url=False, include_input=False):
        loc = ".".join(str(part) for part in error["loc"]) or "settings"
        lines.append(f"  - {loc}: {error['msg']}")
    return "\n".join(lines)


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

    # --- Clientes LLM: Jev y DeepSeek Flash (Fase 3) ---
    #: Llave API de Jev (solo por entorno en staging/production).
    jev_api_key: SecretStr = SecretStr("dev-only-jev-api-key")
    #: URL base OpenAI-compatible del endpoint de Jev.
    jev_base_url: str = "https://api.jev.example/v1"
    #: Identificador del modelo Jev para filtro de inyección.
    jev_model: str = "jev-guard-v1"

    #: Llave API de DeepSeek (solo por entorno en staging/production).
    deepseek_api_key: SecretStr = SecretStr("dev-only-deepseek-api-key")
    #: URL base OpenAI-compatible del endpoint de DeepSeek.
    deepseek_base_url: str = "https://api.deepseek.com/v1"
    #: Identificador del modelo DeepSeek Flash (segundo juez y clasificador).
    deepseek_model: str = "deepseek-flash"

    #: Timeout HTTP por llamada LLM (segundos).
    llm_timeout_seconds: float = Field(default=10.0, gt=0)

    # --- Moderación y umbrales (Fase 3) ---
    #: Umbral de bloqueo inmediato de Jev (true >= umbral → rejected).
    moderation_block_threshold: float = Field(default=0.85, ge=0.0, le=1.0)
    #: Umbral de riesgo a partir del cual el anuncio pasa al segundo juez.
    moderation_review_threshold: float = Field(default=0.35, ge=0.0, le=1.0)
    #: Confianza mínima para reclasificar automáticamente una subcategoría.
    moderation_reclassify_threshold: float = Field(default=0.85, ge=0.0, le=1.0)

    #: Fragmentación de texto para Jev (500-1000 tokens por trozo).
    moderation_chunk_min_tokens: int = Field(default=500, ge=1)
    moderation_chunk_max_tokens: int = Field(default=1000, ge=1)
    moderation_chunk_overlap_tokens: int = Field(default=50, ge=0)

    #: Presupuesto máximo de tokens y costo USD por anuncio moderado.
    moderation_max_tokens_per_ad: int = Field(default=12000, ge=1)
    moderation_max_cost_usd_per_ad: float = Field(default=0.02, gt=0)

    # --- Cola de moderación en Redis Streams (Fase 3) ---
    moderation_stream: str = "tianguis:ads:events"
    moderation_consumer_group: str = "moderation-workers"
    moderation_dlq_stream: str = "tianguis:ads:dlq"
    moderation_max_retries: int = Field(default=3, ge=1)
    moderation_backoff_base_seconds: float = Field(default=1.0, gt=0)
    moderation_claim_idle_ms: int = Field(default=60000, ge=1)

    @model_validator(mode="after")
    def _validate_moderation_and_secrets(self) -> Settings:
        """Valida invariantes de umbrales/fragmentación y secretos en staging/production."""
        if self.moderation_review_threshold >= self.moderation_block_threshold:
            raise ValueError(
                "moderation_review_threshold must be strictly less than moderation_block_threshold"
            )
        if self.moderation_chunk_min_tokens > self.moderation_chunk_max_tokens:
            raise ValueError(
                "moderation_chunk_min_tokens must be less than or equal to "
                "moderation_chunk_max_tokens"
            )
        if self.moderation_chunk_overlap_tokens >= self.moderation_chunk_min_tokens:
            raise ValueError(
                "moderation_chunk_overlap_tokens must be strictly less than "
                "moderation_chunk_min_tokens"
            )
        if self.environment in STRICT_ENVIRONMENTS:
            violations: list[str] = []
            for field_name in REQUIRED_SECRET_FIELDS:
                secret: SecretStr = getattr(self, field_name)
                reason = _secret_violation_reason(secret.get_secret_value())
                if reason is not None:
                    env_var = f"TIANGUIS_{field_name.upper()}"
                    violations.append(f"{env_var} ({field_name}) {reason}")
            if violations:
                details = "; ".join(violations)
                raise ValueError(f"invalid secrets for environment '{self.environment}': {details}")
        return self


@lru_cache
def get_settings() -> Settings:
    """Devuelve la configuración resuelta (cacheada por proceso)."""
    return Settings()
