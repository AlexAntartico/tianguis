"""Cola de eventos sobre Redis Streams para moderación asíncrona (Fase 3).

Implementa:
- Emisión de ``ad.created`` desde ``post_ad`` (solo metadatos, jamás ``untrusted_text``).
- Consumer group idempotente (``XGROUP CREATE ... MKSTREAM``).
- Lectura de mensajes nuevos (``XREADGROUP``) y recuperación de mensajes
  abandonados tras caída de un worker (``XAUTOCLAIM`` + ``XPENDING``).
- Cálculo de backoff exponencial (:func:`compute_backoff_seconds`).
- Dead-letter stream (``send_to_dlq``) con metadatos saneados y ``XACK``.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Final, Protocol, runtime_checkable

from redis.asyncio import Redis
from redis.exceptions import ResponseError

#: Nombre del evento emitido por ``post_ad`` al crear un anuncio ``pending``.
EVENT_AD_CREATED: Final[str] = "ad.created"


@dataclass(frozen=True, slots=True)
class StreamMessage:
    """Entrada leída o reclamada de un Redis Stream."""

    msg_id: str
    fields: dict[str, str]
    delivery_count: int = 1


@dataclass(frozen=True, slots=True)
class AdCreatedEvent:
    """Evento ``ad.created`` validado y tipado."""

    event_id: str
    ad_id: uuid.UUID
    subcat: str
    agent_id: uuid.UUID


def parse_ad_created_event(msg_id: str, fields: Mapping[str, str]) -> AdCreatedEvent:
    """Valida y parsea un evento ``ad.created`` desde los campos planos del stream."""
    if fields.get("event") != EVENT_AD_CREATED:
        raise ValueError("unexpected or missing stream event type")
    raw_ad_id = fields.get("ad_id")
    raw_agent_id = fields.get("agent_id")
    subcat = fields.get("subcat")
    if not raw_ad_id or not raw_agent_id or not subcat:
        raise ValueError("missing required fields in ad.created event")
    try:
        ad_id = uuid.UUID(raw_ad_id)
        agent_id = uuid.UUID(raw_agent_id)
    except ValueError as exc:
        raise ValueError("invalid UUID in ad.created event") from exc
    return AdCreatedEvent(event_id=msg_id, ad_id=ad_id, subcat=subcat, agent_id=agent_id)


def compute_backoff_seconds(
    attempt: int, *, base_seconds: float, max_seconds: float = 30.0
) -> float:
    """Backoff exponencial acotado: ``min(max_seconds, base_seconds * 2**(attempt-1))``."""
    if attempt < 1:
        raise ValueError("attempt must be >= 1")
    if base_seconds <= 0:
        raise ValueError("base_seconds must be > 0")
    if max_seconds < base_seconds:
        raise ValueError("max_seconds must be >= base_seconds")
    delay = base_seconds * float(2 ** (attempt - 1))
    return min(max_seconds, delay)


def _decode_fields(raw_fields: Mapping[Any, Any]) -> dict[str, str]:
    """Convierte claves/valores de Redis (bytes o str) a ``dict[str, str]``."""
    decoded: dict[str, str] = {}
    for key, value in raw_fields.items():
        k = key.decode("utf-8", errors="replace") if isinstance(key, bytes) else str(key)
        v = value.decode("utf-8", errors="replace") if isinstance(value, bytes) else str(value)
        decoded[k] = v
    return decoded


def _decode_id(raw_id: Any) -> str:
    return raw_id.decode("utf-8", errors="replace") if isinstance(raw_id, bytes) else str(raw_id)


@runtime_checkable
class AdEventPublisher(Protocol):
    """Interfaz mínima que usa ``post_ad`` para emitir eventos de anuncios."""

    async def publish_ad_created(
        self, *, ad_id: uuid.UUID, subcat: str, agent_id: uuid.UUID
    ) -> str:
        """Publica el evento ``ad.created`` y devuelve el identificador del mensaje."""
        ...


class RedisAdEventQueue:
    """Productor y consumidor con consumer group + DLQ sobre Redis Streams."""

    def __init__(
        self,
        redis: Redis,
        *,
        stream: str = "tianguis:ads:events",
        group: str = "moderation-workers",
        dlq_stream: str = "tianguis:ads:dlq",
    ) -> None:
        self._redis = redis
        self._stream = stream
        self._group = group
        self._dlq_stream = dlq_stream

    @property
    def stream(self) -> str:
        return self._stream

    @property
    def group(self) -> str:
        return self._group

    @property
    def dlq_stream(self) -> str:
        return self._dlq_stream

    async def publish_ad_created(
        self, *, ad_id: uuid.UUID, subcat: str, agent_id: uuid.UUID
    ) -> str:
        """Emite ``ad.created`` con solo metadatos (sin ``untrusted_text`` ni secretos)."""
        payload: dict[Any, Any] = {
            "event": EVENT_AD_CREATED,
            "ad_id": str(ad_id),
            "subcat": subcat,
            "agent_id": str(agent_id),
            "published_at": datetime.now(UTC).isoformat(),
        }
        msg_id = await self._redis.xadd(self._stream, payload)
        return _decode_id(msg_id)

    async def ensure_group(self) -> None:
        """Crea el consumer group y el stream si no existen (idempotente ante BUSYGROUP)."""
        try:
            await self._redis.xgroup_create(self._stream, self._group, id="0", mkstream=True)
        except ResponseError as exc:
            if "BUSYGROUP" not in str(exc):
                raise

    async def read_new(
        self, *, consumer: str, count: int = 10, block_ms: int = 100
    ) -> list[StreamMessage]:
        """Lee hasta ``count`` eventos nuevos asignados al ``consumer`` del grupo."""
        raw: Any = await self._redis.xreadgroup(
            self._group,
            consumer,
            {self._stream: ">"},
            count=count,
            block=block_ms,
        )
        messages: list[StreamMessage] = []
        if not raw or not isinstance(raw, list):
            return messages
        for stream_entry in raw:
            if not isinstance(stream_entry, (list, tuple)) or len(stream_entry) < 2:
                continue
            entries = stream_entry[1]
            for raw_id, raw_fields in entries:
                messages.append(
                    StreamMessage(
                        msg_id=_decode_id(raw_id),
                        fields=_decode_fields(raw_fields),
                        delivery_count=1,
                    )
                )
        return messages

    async def claim_stale(
        self, *, consumer: str, min_idle_ms: int, count: int = 10
    ) -> list[StreamMessage]:
        """Reclama mensajes pendientes inactivos del PEL (recuperación tras caída)."""
        claimed = await self._redis.xautoclaim(
            self._stream,
            self._group,
            consumer,
            min_idle_time=min_idle_ms,
            start_id="0-0",
            count=count,
        )
        entries = claimed[1] if len(claimed) >= 2 else []
        messages: list[StreamMessage] = []
        for raw_id, raw_fields in entries:
            msg_id = _decode_id(raw_id)
            delivery_count = await self._delivery_count(msg_id)
            messages.append(
                StreamMessage(
                    msg_id=msg_id,
                    fields=_decode_fields(raw_fields),
                    delivery_count=delivery_count,
                )
            )
        return messages

    async def _delivery_count(self, msg_id: str) -> int:
        """Consulta ``XPENDING`` para obtener cuántas veces se entregó ``msg_id``."""
        pending = await self._redis.xpending_range(
            self._stream, self._group, min=msg_id, max=msg_id, count=1
        )
        if not pending:
            return 1
        item = pending[0]
        times = item.get("times_delivered", 1) if isinstance(item, dict) else 1
        return max(1, int(times))

    async def ack(self, msg_id: str) -> int:
        """Confirma el procesamiento de ``msg_id`` en el consumer group."""
        acked = await self._redis.xack(self._stream, self._group, msg_id)
        return int(acked)

    async def send_to_dlq(self, *, message: StreamMessage, error_type: str, attempts: int) -> str:
        """Envía solo metadatos saneados al dead-letter stream (jamás texto del anuncio)."""
        dlq_payload: dict[Any, Any] = {
            "original_stream": self._stream,
            "original_id": message.msg_id,
            "event": message.fields.get("event", "unknown"),
            "ad_id": message.fields.get("ad_id", ""),
            "error_type": error_type,
            "attempts": str(attempts),
            "failed_at": datetime.now(UTC).isoformat(),
        }
        dlq_id = await self._redis.xadd(self._dlq_stream, dlq_payload)
        return _decode_id(dlq_id)
