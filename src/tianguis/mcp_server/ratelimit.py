"""Rate limit por token: ventana deslizante atómica en Redis (plan D3)."""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Final

from redis.asyncio import Redis


@dataclass(frozen=True, slots=True)
class RateLimitResult:
    """Veredicto de una llamada: allowed + retry_after en segundos (None si allowed)."""

    allowed: bool
    retry_after: float | None


class RateLimitExceededError(Exception):
    """La llamada excede el límite; retry_after en segundos."""

    def __init__(self, *, retry_after: float) -> None:
        super().__init__(f"rate limit exceeded; retry_after={retry_after}s")
        self._retry_after = retry_after

    @property
    def retry_after(self) -> float:
        """Segundos que el agente debe esperar antes de reintentar."""
        return self._retry_after


#: Script Lua de la ventana deslizante: UNA sola llamada EVAL es atómica en
#: Redis, así que expulsar viejos, contar, insertar y fijar el TTL ocurren sin
#: carreras entre peticiones concurrentes.
#:
#: - ``KEYS[1]``: clave del ZSET (``rl:<token>``).
#: - ``ARGV[1]``: ``now_ms`` (epoch en milisegundos).
#: - ``ARGV[2]``: ``window_ms`` (tamaño de la ventana en milisegundos).
#: - ``ARGV[3]``: ``max_calls`` (límite de llamadas por ventana).
#: - ``ARGV[4]``: ``member`` (miembro único de esta llamada).
#:
#: Devuelve ``{allowed(0/1), retry_after_ms}`` con ``retry_after_ms = 0``
#: cuando la llamada se permite.
SLIDING_WINDOW_LUA: Final[str] = """\
local key = KEYS[1]
local now_ms = tonumber(ARGV[1])
local window_ms = tonumber(ARGV[2])
local max_calls = tonumber(ARGV[3])

redis.call('ZREMRANGEBYSCORE', key, 0, now_ms - window_ms)
local count = redis.call('ZCARD', key)
if count >= max_calls then
    local oldest = redis.call('ZRANGE', key, 0, 0, 'WITHSCORES')
    local retry_ms = window_ms
    if oldest[2] then
        retry_ms = math.max(0, tonumber(oldest[2]) + window_ms - now_ms)
    end
    return {0, retry_ms}
end
redis.call('ZADD', key, now_ms, ARGV[4])
redis.call('PEXPIRE', key, window_ms)
return {1, 0}
"""


def sliding_window_decision(
    *,
    count: int,
    oldest_score_ms: float | None,
    now_ms: float,
    window_ms: float,
    max_calls: int,
) -> tuple[bool, float | None]:
    """Decisión pura espejo del Lua (para unit tests): ``(allowed, retry_after_ms)``.

    Semántica idéntica a ``SLIDING_WINDOW_LUA`` sobre el estado ya expulsado:
    ``count >= max_calls`` deniega con ``retry_ms = max(0, oldest + window -
    now)`` en milisegundos; si ``oldest`` es ``None``, ``retry_ms = window_ms``.
    Siempre normaliza el retry a ``>= 0`` y usa MS (devuelve retry en MS).
    """
    if count < max_calls:
        return True, None
    if oldest_score_ms is None:
        return False, float(window_ms)
    return False, max(0.0, oldest_score_ms + window_ms - now_ms)


def _build_member(now_ms: int) -> str:
    """Miembro único del ZSET para una llamada, incluso con el mismo reloj."""
    return f"{now_ms}-{uuid.uuid4().hex}"


class SlidingWindowRateLimiter:
    """Rate limit por clave con ventana deslizante atómica en Redis.

    Sin estado en memoria del servidor: cada clave ``rl:<key>`` es un ZSET de
    Redis cuyos miembros son llamadas (score = ``now_ms``). Toda la decisión
    (expulsar lo viejo, contar, insertar, TTL) ocurre en UNA llamada EVAL del
    script ``SLIDING_WINDOW_LUA``, lo que la hace atómica ante ráfagas
    concurrentes.
    """

    def __init__(
        self,
        redis: Redis,
        *,
        max_calls: int,
        window_seconds: float,
        now: Callable[[], float] = time.time,
    ) -> None:
        """Valida ``max_calls >= 1`` y ``window_seconds > 0`` (``ValueError``).

        ``now`` es inyectable para pruebas (reloj simulado).
        """
        if max_calls < 1:
            raise ValueError(f"max_calls debe ser >= 1 (se recibió {max_calls})")
        if window_seconds <= 0:
            raise ValueError(f"window_seconds debe ser > 0 (se recibió {window_seconds})")
        self._redis = redis
        self._max_calls = max_calls
        self._window_seconds = window_seconds
        self._now = now

    async def check(self, key: str) -> RateLimitResult:
        """Registra la llamada y decide, ATÓMICAMENTE, vía EVAL del script Lua.

        - clave Redis: ``f"rl:{key}"``.
        - ``now_ms = int(self._now() * 1000)``; ``window_ms = int(window_seconds * 1000)``.
        - miembro único del ZSET: ``f"{now_ms}-{uuid.uuid4().hex}"``.
        - el Lua devuelve ``[allowed(0/1), retry_after_ms]``; ``retry_after``
          queda en segundos (``float``), ``None`` si allowed.
        """
        redis_key = f"rl:{key}"
        now_ms = int(self._now() * 1000)
        window_ms = int(self._window_seconds * 1000)
        member = _build_member(now_ms)
        response = await self._redis.eval(
            SLIDING_WINDOW_LUA, 1, redis_key, now_ms, window_ms, self._max_calls, member
        )
        allowed_flag, retry_ms = response[0], response[1]
        if int(allowed_flag) == 1:
            return RateLimitResult(allowed=True, retry_after=None)
        return RateLimitResult(allowed=False, retry_after=int(retry_ms) / 1000.0)
