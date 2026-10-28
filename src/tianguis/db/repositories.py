"""Repositorios asíncronos de taxonomía y anuncios (capa de acceso a datos).

Cada repositorio recibe una ``AsyncSession`` externa y no gestiona
transacciones: quien llama decide cuándo hacer ``commit``/``rollback``.
"""

from __future__ import annotations

import base64
import json
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Final

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from tianguis.domain.models import Ad, Agent, Category

#: Límite máximo de resultados por página de ``AdsRepository.search``.
MAX_SEARCH_LIMIT: Final[int] = 25


def _encode_cursor(created_at: datetime, ad_id: uuid.UUID) -> str:
    """Codifica la posición keyset ``(created_at, id)`` como cursor opaco.

    El cursor es JSON ``{"created_at": <ISO-8601 con timezone>, "id": <uuid>}``
    serializado en base64url.
    """
    payload = json.dumps(
        {"created_at": created_at.isoformat(), "id": str(ad_id)},
        separators=(",", ":"),
        sort_keys=True,
    )
    return base64.urlsafe_b64encode(payload.encode("utf-8")).decode("ascii")


def _decode_cursor(cursor: str) -> tuple[datetime, uuid.UUID]:
    """Decodifica un cursor de ``_encode_cursor``; cursor malformado → ``ValueError``."""
    try:
        payload = json.loads(base64.urlsafe_b64decode(cursor.encode("ascii")))
        created_at = datetime.fromisoformat(payload["created_at"])
        ad_id = uuid.UUID(str(payload["id"]))
    except (TypeError, KeyError, ValueError) as exc:
        raise ValueError(f"cursor malformado: {cursor!r}") from exc
    if created_at.tzinfo is None:
        raise ValueError("cursor sin zona horaria en created_at")
    return created_at, ad_id


class TaxonomyRepository:
    """Lecturas de la taxonomía: categorías raíz, subcategorías y consulta por código."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_categories(self, parent: str | None = None) -> list[Category]:
        """Lista raíces (``parent=None``) o los hijos de ``parent``, por ``code`` asc."""
        stmt = select(Category).order_by(Category.code.asc())
        if parent is None:
            stmt = stmt.where(Category.parent_code.is_(None))
        else:
            stmt = stmt.where(Category.parent_code == parent)
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def get(self, code: str) -> Category | None:
        """Devuelve la categoría con código ``code`` o ``None`` si no existe."""
        return await self._session.get(Category, code)


class AdsRepository:
    """Escritura y lectura de anuncios con paginación keyset por ``(created_at, id)``."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(
        self,
        *,
        agent_id: uuid.UUID,
        subcat_code: str,
        title: str,
        body: str,
        attributes: dict[str, Any] | None = None,
        price: Decimal | None = None,
        currency: str | None = None,
        location: str | None = None,
    ) -> Ad:
        """Crea un anuncio en estado ``pending`` y lo deja visible en la sesión.

        Hace ``add`` + ``flush`` + ``refresh`` para poblar los defaults de la base
        (``id``, ``created_at``) antes de devolver la entidad.
        """
        ad = Ad(
            agent_id=agent_id,
            subcat_code=subcat_code,
            title=title,
            body=body,
            attributes={} if attributes is None else attributes,
            price=price,
            currency=currency,
            location=location,
            status="pending",
        )
        self._session.add(ad)
        await self._session.flush()
        await self._session.refresh(ad)
        return ad

    async def get(self, ad_id: uuid.UUID) -> Ad | None:
        """Devuelve el anuncio con id ``ad_id`` o ``None`` si no existe."""
        return await self._session.get(Ad, ad_id)

    async def search(
        self,
        subcat_code: str,
        *,
        status: str | None = None,
        limit: int = 25,
        cursor: str | None = None,
    ) -> tuple[list[Ad], str | None]:
        """Busca anuncios de una subcategoría, orden descendente por ``(created_at, id)``.

        Paginación keyset: ``cursor`` es el cursor opaco del último elemento
        devuelto (``_encode_cursor``). Devuelve ``(ads, next_cursor)`` con
        ``next_cursor=None`` cuando no hay más resultados. ``limit`` debe ser un
        entero entre 1 y ``MAX_SEARCH_LIMIT``; un cursor malformado o un límite
        inválido lanzan ``ValueError``.
        """
        _validate_limit(limit)
        stmt = select(Ad).where(Ad.subcat_code == subcat_code)
        if status is not None:
            stmt = stmt.where(Ad.status == status)
        if cursor is not None:
            cursor_created_at, cursor_id = _decode_cursor(cursor)
            stmt = stmt.where(
                or_(
                    Ad.created_at < cursor_created_at,
                    and_(Ad.created_at == cursor_created_at, Ad.id < cursor_id),
                )
            )
        stmt = stmt.order_by(Ad.created_at.desc(), Ad.id.desc()).limit(limit + 1)
        result = await self._session.execute(stmt)
        rows = list(result.scalars().all())
        if len(rows) > limit:
            page = rows[:limit]
            last = page[-1]
            return page, _encode_cursor(last.created_at, last.id)
        return rows, None


def _validate_limit(limit: int) -> None:
    """Valida que ``limit`` sea un entero en ``[1, MAX_SEARCH_LIMIT]``."""
    if isinstance(limit, bool) or not isinstance(limit, int):
        raise ValueError(f"limit debe ser un entero, no {type(limit).__name__}")
    if not 1 <= limit <= MAX_SEARCH_LIMIT:
        raise ValueError(f"limit debe estar entre 1 y {MAX_SEARCH_LIMIT}: {limit}")


class AgentsRepository:
    """Lectura y creación de agentes (tokens hasheados)."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_token_hash(self, token_hash: str) -> Agent | None:
        """Devuelve el agente cuyo ``token_hash`` coincide exactamente, o ``None``."""
        stmt = select(Agent).where(Agent.token_hash == token_hash)
        result = await self._session.execute(stmt)
        agent: Agent | None = result.scalars().first()
        return agent

    async def create(self, *, display_name: str, token_hash: str) -> Agent:
        """Crea un agente y lo deja visible en la sesión (``add`` + ``flush`` + ``refresh``).

        ``status`` queda con el default ``'active'``; quien llama decide cuándo
        hacer ``commit``/``rollback``.
        """
        agent = Agent(display_name=display_name, token_hash=token_hash)
        self._session.add(agent)
        await self._session.flush()
        await self._session.refresh(agent)
        return agent
