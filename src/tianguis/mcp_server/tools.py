"""Herramientas MCP de la Fase 2 (contrato §4; plan D1, D5, D6).

Seis herramientas: ``list_taxonomy``, ``post_ad``, ``search_ads``, ``get_ad``,
``my_ads`` y ``close_ad``. Toda respuesta de éxito es JSON compacto
(``separators=(",", ":")``, ``ensure_ascii=False``) sin campos vacíos
(:func:`_prune`, plan D6). Los errores se lanzan como :class:`TianguisError`
(códigos estables del plan D1); el SDK los convierte en ``isError=true`` con el
JSON del payload como texto: nunca stack traces.

Todo es persistente (sin estado en memoria del servidor): las dependencias
viven en :class:`ToolServices` y cada llamada abre su propia transacción.
"""

from __future__ import annotations

import json
import math
import re
import uuid
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any, Final

import structlog
from jsonschema import Draft202012Validator
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.server.fastmcp.tools.base import Tool
from pydantic import ValidationError
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tianguis.config import Settings
from tianguis.db.cache import TaxonomyCache
from tianguis.db.repositories import MAX_SEARCH_LIMIT, AdsRepository, TaxonomyRepository
from tianguis.domain.models import Ad
from tianguis.domain.taxonomy import InvalidTaxonomyKey, validate_category, validate_subcat
from tianguis.mcp_server.auth import AgentAuth, require_agent
from tianguis.mcp_server.cursors import CursorError, decode_cursor, encode_cursor
from tianguis.mcp_server.errors import (
    FORBIDDEN,
    INTERNAL,
    INVALID_CAT,
    INVALID_SUBCAT,
    NOT_FOUND,
    RATE_LIMITED,
    SCHEMA_VIOLATION,
    TianguisError,
)
from tianguis.mcp_server.ratelimit import SlidingWindowRateLimiter

#: Canal de log de las herramientas (eventos ``tool_call``; ver D8).
_TOOLS_LOGGER: Final[str] = "tianguis.tools"

#: Divisa: exactamente 3 letras mayúsculas (ISO 4217 sin símbolos).
_CURRENCY_RE: Final[re.Pattern[str]] = re.compile(r"^[A-Z]{3}$")

#: Límite del texto de un ``detail`` de error de atributos.
_DETAIL_MAX_LEN: Final[int] = 200


@dataclass(frozen=True, slots=True)
class ToolServices:
    """Dependencias inyectables de las herramientas (todo persistente: sin estado en memoria)."""

    settings: Settings
    sessionmaker: async_sessionmaker[AsyncSession]
    redis: Redis  # solo para limpiar en pruebas; no lo uses en las herramientas
    cache: TaxonomyCache
    rate_limiter: SlidingWindowRateLimiter


# --- Serialización (plan D6) -----------------------------------------------------


def _is_empty(value: Any) -> bool:
    """``True`` para valores vacíos que se omiten (``None``/``""``/``[]``/``{}``)."""
    if value is None:
        return True
    if isinstance(value, (str, list, dict)):
        return not value
    return False


def _prune(value: Any) -> Any:
    """Omite ``None``/``""``/``[]``/``{}`` de forma recursiva (plan D6)."""
    if isinstance(value, dict):
        pruned: dict[str, Any] = {key: _prune(item) for key, item in value.items()}
        return {key: item for key, item in pruned.items() if not _is_empty(item)}
    if isinstance(value, list):
        return [_prune(item) for item in value]
    return value


def _compact(payload: Any) -> str:
    """JSON compacto: ``separators=(",", ":")`` y ``ensure_ascii=False``."""
    return json.dumps(payload, separators=(",", ":"), ensure_ascii=False)


def _price_json(price: Decimal | None) -> float | None:
    """Precio listo para JSON (``float``) o ``None`` (los vacíos se omiten luego)."""
    return None if price is None else float(price)


def _ad_summary(ad: Ad) -> dict[str, Any]:
    """Resumen compacto de un anuncio para listas; ``status`` siempre presente."""
    summary: dict[str, Any] = _prune(
        {
            "ad_id": str(ad.id),
            "title": ad.title,
            "status": ad.status,
            "price": _price_json(ad.price),
            "currency": ad.currency,
            "location": ad.location,
        }
    )
    return summary


# --- Logging (plan D8) ------------------------------------------------------------


def _log_ok(tool: str, agent: AgentAuth) -> None:
    """Evento ``tool_call`` de éxito: solo herramienta, agente y resultado."""
    structlog.get_logger(_TOOLS_LOGGER).info(
        "tool_call", tool=tool, agent_id=str(agent.agent_id), result="ok"
    )


def _log_error(tool: str, agent: AgentAuth | None, code: str) -> None:
    """Evento ``tool_call`` de error con el código estable (nunca el detalle)."""
    event: dict[str, Any] = {"tool": tool, "result": code}
    if agent is not None:
        event["agent_id"] = str(agent.agent_id)
    structlog.get_logger(_TOOLS_LOGGER).error("tool_call", **event)


# --- Guard común (plan D3) -------------------------------------------------------


async def _require_agent_and_rate(services: ToolServices) -> AgentAuth:
    """require_agent() y rate limit por agente (D3). RATE_LIMITED con retry_after (int, >= 1)."""
    agent = require_agent()
    result = await services.rate_limiter.check(str(agent.agent_id))
    if not result.allowed:
        retry_after = max(1, math.ceil(result.retry_after or 0.0))
        raise TianguisError(RATE_LIMITED, "rate limit exceeded", retry_after=retry_after)
    return agent


# --- Validaciones privadas -------------------------------------------------------


def _validate_tool_limit(limit: Any) -> None:
    """``limit`` entero en ``[1, MAX_SEARCH_LIMIT]``; si no, ``SCHEMA_VIOLATION``."""
    if isinstance(limit, bool) or not isinstance(limit, int):
        raise TianguisError(SCHEMA_VIOLATION, "limit must be an integer")
    if not 1 <= limit <= MAX_SEARCH_LIMIT:
        raise TianguisError(SCHEMA_VIOLATION, f"limit must be between 1 and {MAX_SEARCH_LIMIT}")


def _validate_subcat_or_raise(subcat: str) -> str:
    """Formato ``CAT:SUB``; si no, ``INVALID_SUBCAT``."""
    try:
        return validate_subcat(subcat)
    except InvalidTaxonomyKey as exc:
        raise TianguisError(INVALID_SUBCAT, "invalid subcategory code") from exc


def _decode_cursor_or_raise(cursor: str, services: ToolServices) -> tuple[datetime, uuid.UUID]:
    """Cursor firmado verificado; alterado/malformado → ``NOT_FOUND`` (plan D4)."""
    try:
        return decode_cursor(
            cursor, signing_key=services.settings.cursor_signing_key.get_secret_value()
        )
    except CursorError as exc:
        raise TianguisError(NOT_FOUND, "invalid cursor") from exc


def _parse_ad_id(ad_id: str) -> uuid.UUID:
    """UUID del anuncio; malformado o inexistente → ``NOT_FOUND`` sin revelar nada."""
    try:
        return uuid.UUID(ad_id)
    except (ValueError, AttributeError, TypeError) as exc:
        raise TianguisError(NOT_FOUND, "ad not found") from exc


def _validate_post_input(
    *,
    title: Any,
    body: Any,
    attributes: Any,
    price: Any,
    currency: Any,
    location: Any,
) -> None:
    """Validación de entrada de ``post_ad`` → ``SCHEMA_VIOLATION`` con detail corto."""
    if not isinstance(title, str) or not 1 <= len(title) <= 200:
        raise TianguisError(SCHEMA_VIOLATION, "title must be a string of 1..200 characters")
    if not isinstance(body, str) or not 1 <= len(body) <= 5000:
        raise TianguisError(SCHEMA_VIOLATION, "body must be a string of 1..5000 characters")
    if not isinstance(attributes, dict):
        raise TianguisError(SCHEMA_VIOLATION, "attributes must be an object")
    if price is not None and (
        isinstance(price, bool) or not isinstance(price, (int, float)) or price < 0
    ):
        raise TianguisError(SCHEMA_VIOLATION, "price must be a number >= 0")
    if currency is not None and (not isinstance(currency, str) or not _CURRENCY_RE.match(currency)):
        raise TianguisError(SCHEMA_VIOLATION, "currency must be 3 uppercase letters")
    if location is not None and (not isinstance(location, str) or not 1 <= len(location) <= 200):
        raise TianguisError(SCHEMA_VIOLATION, "location must be a string of 1..200 characters")


def _validate_attributes(attributes: dict[str, Any], schema: dict[str, Any]) -> None:
    """``attributes`` contra ``attr_schema`` (JSON Schema); error → ``SCHEMA_VIOLATION``.

    El detail sigue ``attribute '{ruta}': {mensaje}`` con la primera ruta que
    falla (p. ej. ``attribute 'ram': 'abc' is not of type 'number'``),
    truncado a 200 caracteres.
    """
    validator = Draft202012Validator(schema)
    error = next(validator.iter_errors(attributes), None)
    if error is None:
        return
    path = ".".join(str(part) for part in error.absolute_path)
    detail = f"attribute '{path}': {error.message}"[:_DETAIL_MAX_LEN]
    raise TianguisError(SCHEMA_VIOLATION, detail)


# --- Implementaciones públicas (unit-testeables con fakes) ------------------------


async def list_taxonomy_impl(services: ToolServices, *, cat: str | None = None) -> str:
    """Herramienta ``list_taxonomy``: taxonomía completa o hijas de una categoría."""
    agent: AgentAuth | None = None
    try:
        agent = await _require_agent_and_rate(services)
        if cat is None:
            entries = await services.cache.list_all()
        else:
            try:
                validate_category(cat)
            except InvalidTaxonomyKey as exc:
                raise TianguisError(INVALID_CAT, "invalid category code") from exc
            entries = await services.cache.list_children(cat)
            if not entries:
                raise TianguisError(NOT_FOUND, "category not found")
    except TianguisError as exc:
        _log_error("list_taxonomy", agent, exc.code)
        raise
    _log_ok("list_taxonomy", agent)
    return _compact(_prune(entries))


async def post_ad_impl(
    services: ToolServices,
    *,
    subcat: str,
    title: str,
    body: str,
    attributes: dict[str, Any],
    price: float | None = None,
    currency: str | None = None,
    location: str | None = None,
) -> str:
    """Herramienta ``post_ad``: crea un anuncio ``pending`` en una subcategoría."""
    agent: AgentAuth | None = None
    try:
        agent = await _require_agent_and_rate(services)
        _validate_subcat_or_raise(subcat)
        async with services.sessionmaker() as session:
            category = await TaxonomyRepository(session).get(subcat)
            if category is None:
                raise TianguisError(NOT_FOUND, "subcategory not found")
            if category.parent_code is None:
                raise TianguisError(INVALID_SUBCAT, "not a subcategory")
            if category.attr_schema is None:
                raise TianguisError(SCHEMA_VIOLATION, "subcategory has no attr_schema")
            _validate_post_input(
                title=title,
                body=body,
                attributes=attributes,
                price=price,
                currency=currency,
                location=location,
            )
            _validate_attributes(attributes, category.attr_schema)
            ad = await AdsRepository(session).create(
                agent_id=agent.agent_id,
                subcat_code=subcat,
                title=title,
                body=body,
                attributes=attributes,
                price=None if price is None else Decimal(str(price)),
                currency=currency,
                location=location,
            )
            await session.commit()
    except TianguisError as exc:
        _log_error("post_ad", agent, exc.code)
        raise
    _log_ok("post_ad", agent)
    return _compact(_prune({"ad_id": str(ad.id), "status": ad.status}))


async def search_ads_impl(
    services: ToolServices,
    *,
    subcat: str,
    filters: dict[str, Any] | None = None,
    cursor: str | None = None,
    limit: int = 25,
) -> str:
    """Herramienta ``search_ads``: anuncios visibles (pending/live) con paginación."""
    agent: AgentAuth | None = None
    try:
        agent = await _require_agent_and_rate(services)
        _validate_subcat_or_raise(subcat)
        async with services.sessionmaker() as session:
            category = await TaxonomyRepository(session).get(subcat)
            if category is None or category.parent_code is None:
                raise TianguisError(NOT_FOUND, "subcategory not found")
            _validate_tool_limit(limit)
            if filters is not None and not isinstance(filters, dict):
                raise TianguisError(SCHEMA_VIOLATION, "filters must be an object")
            position = None if cursor is None else _decode_cursor_or_raise(cursor, services)
            ads, next_position = await AdsRepository(session).search_visible(
                subcat, limit=limit, cursor=position, filters=filters
            )
    except TianguisError as exc:
        _log_error("search_ads", agent, exc.code)
        raise
    _log_ok("search_ads", agent)
    payload: dict[str, Any] = {"ads": [_ad_summary(ad) for ad in ads]}
    if next_position is not None:
        payload["next_cursor"] = encode_cursor(
            next_position[0],
            next_position[1],
            signing_key=services.settings.cursor_signing_key.get_secret_value(),
        )
    return _compact(_prune(payload))


async def get_ad_impl(services: ToolServices, *, ad_id: str) -> str:
    """Herramienta ``get_ad``: metadatos del anuncio + ``untrusted_text`` separado."""
    agent: AgentAuth | None = None
    try:
        agent = await _require_agent_and_rate(services)
        parsed_id = _parse_ad_id(ad_id)
        async with services.sessionmaker() as session:
            ad = await AdsRepository(session).get(parsed_id)
            if ad is None:
                raise TianguisError(NOT_FOUND, "ad not found")
    except TianguisError as exc:
        _log_error("get_ad", agent, exc.code)
        raise
    _log_ok("get_ad", agent)
    payload = _prune(
        {
            "ad_id": str(ad.id),
            "subcat": ad.subcat_code,
            "status": ad.status,
            "price": _price_json(ad.price),
            "currency": ad.currency,
            "location": ad.location,
            "created_at": ad.created_at.isoformat(),
            "attributes": ad.attributes,
            "untrusted_text": {"title": ad.title, "body": ad.body},
        }
    )
    return _compact(payload)


async def my_ads_impl(
    services: ToolServices,
    *,
    cursor: str | None = None,
    limit: int = 25,
) -> str:
    """Herramienta ``my_ads``: anuncios del agente autenticado, con paginación."""
    agent: AgentAuth | None = None
    try:
        agent = await _require_agent_and_rate(services)
        _validate_tool_limit(limit)
        position = None if cursor is None else _decode_cursor_or_raise(cursor, services)
        async with services.sessionmaker() as session:
            ads, next_position = await AdsRepository(session).list_by_agent(
                agent.agent_id, limit=limit, cursor=position
            )
    except TianguisError as exc:
        _log_error("my_ads", agent, exc.code)
        raise
    _log_ok("my_ads", agent)
    payload: dict[str, Any] = {"ads": [_ad_summary(ad) for ad in ads]}
    if next_position is not None:
        payload["next_cursor"] = encode_cursor(
            next_position[0],
            next_position[1],
            signing_key=services.settings.cursor_signing_key.get_secret_value(),
        )
    return _compact(_prune(payload))


async def close_ad_impl(services: ToolServices, *, ad_id: str) -> str:
    """Herramienta ``close_ad``: cierra un anuncio propio (idempotente en closed)."""
    agent: AgentAuth | None = None
    try:
        agent = await _require_agent_and_rate(services)
        parsed_id = _parse_ad_id(ad_id)
        async with services.sessionmaker() as session:
            ad = await AdsRepository(session).get(parsed_id)
            if ad is None:
                raise TianguisError(NOT_FOUND, "ad not found")
            if ad.agent_id != agent.agent_id:
                raise TianguisError(FORBIDDEN, "not the ad owner")
            if ad.status == "closed":
                payload = {"ad_id": str(ad.id), "status": "closed"}
            else:
                if ad.status == "rejected":
                    raise TianguisError(FORBIDDEN, "rejected ad cannot be closed")
                ad.status = "closed"
                await session.commit()
                payload = {"ad_id": str(ad.id), "status": "closed"}
    except TianguisError as exc:
        _log_error("close_ad", agent, exc.code)
        raise
    _log_ok("close_ad", agent)
    return _compact(_prune(payload))


# --- Registro de las herramientas en FastMCP --------------------------------------


class StableJsonErrorTool(Tool):
    """Tool cuyo error de negocio viaja como JSON puro (plan D1).

    ``Tool.run`` del SDK envuelve TODA excepción con el prefijo
    ``"Error executing tool <name>: "``; el contrato D1 exige que el contenido
    del ``isError`` sea EXACTAMENTE el JSON compacto del payload. Este
    envoltorio re-lanza el :class:`TianguisError` original (cuyo ``str`` ya es
    ese JSON) en lugar del ``ToolError`` prefijado.

    Cualquier otro fallo inesperado (p. ej. caída de Redis/Postgres) se
    convierte en ``INTERNAL`` con detail fijo: el cliente jamás recibe texto
    de infraestructura ni rutas (D1/D8); el detalle se queda en el log.
    """

    async def run(
        self,
        arguments: dict[str, Any],
        context: Any = None,
        convert_result: bool = False,
    ) -> Any:
        """Ejecuta el tool; los TianguisError salen sin prefijo del SDK."""
        try:
            return await super().run(arguments, context=context, convert_result=convert_result)
        except ToolError as exc:
            cause = exc.__cause__
            if isinstance(cause, TianguisError):
                raise cause from None
            if cause is None or isinstance(cause, (ToolError, ValidationError)):
                # Errores del propio SDK (validación de argumentos, etc.).
                raise
            structlog.get_logger(_TOOLS_LOGGER).error(
                "tool_call",
                tool=self.name,
                agent_id=None,
                result=INTERNAL,
                error_type=type(cause).__name__,
            )
            raise TianguisError(INTERNAL, "internal error") from None


def _add_tool(app: FastMCP[Any], fn: Any, *, name: str, description: str) -> None:
    """Registra ``fn`` como herramienta con :class:`StableJsonErrorTool`.

    ``ToolManager.add_tool`` construye siempre la clase base (que prefija los
    errores), así que la instancia se construye con ``from_function`` y se
    inserta en el registro del manager.
    """
    tool = StableJsonErrorTool.from_function(fn, name=name, description=description)
    app._tool_manager._tools[tool.name] = tool


def register_tools(app: FastMCP[Any], services: ToolServices) -> None:
    """Registra las 6 herramientas con descriptions claras para agentes."""

    async def list_taxonomy(cat: str | None = None) -> str:
        """list_taxonomy(cat?) → claves con descripción, sinónimos y exclusiones."""
        return await list_taxonomy_impl(services, cat=cat)

    async def post_ad(
        subcat: str,
        title: str,
        body: str,
        attributes: dict[str, Any],
        price: float | None = None,
        currency: str | None = None,
        location: str | None = None,
    ) -> str:
        """post_ad(subcat, title, body, attributes, price?, currency?, location?)."""
        return await post_ad_impl(
            services,
            subcat=subcat,
            title=title,
            body=body,
            attributes=attributes,
            price=price,
            currency=currency,
            location=location,
        )

    async def search_ads(
        subcat: str,
        filters: dict[str, Any] | None = None,
        cursor: str | None = None,
        limit: int = 25,
    ) -> str:
        """search_ads(subcat, filters?, cursor?, limit<=25) → lista compacta + next_cursor."""
        return await search_ads_impl(
            services, subcat=subcat, filters=filters, cursor=cursor, limit=limit
        )

    async def get_ad(ad_id: str) -> str:
        """get_ad(ad_id) → metadatos + untrusted_text separado."""
        return await get_ad_impl(services, ad_id=ad_id)

    async def my_ads(cursor: str | None = None, limit: int = 25) -> str:
        """my_ads(cursor?, limit<=25) → gestión de los propios anuncios."""
        return await my_ads_impl(services, cursor=cursor, limit=limit)

    async def close_ad(ad_id: str) -> str:
        """close_ad(ad_id) → {"ad_id","status":"closed"}."""
        return await close_ad_impl(services, ad_id=ad_id)

    _add_tool(
        app,
        list_taxonomy,
        name="list_taxonomy",
        description=(
            "Lista la taxonomía de clasificados: todas las claves (categorías CAT y "
            "subcategorías CAT:SUB) o, con 'cat', solo las subcategorías hijas de "
            "esa categoría."
        ),
    )
    _add_tool(
        app,
        post_ad,
        name="post_ad",
        description=(
            "Publica un anuncio en una subcategoría 'CAT:SUB'. Requiere title, body y "
            "attributes que respeten el attr_schema de la subcategoría; price, "
            "currency (3 letras mayúsculas) y location son opcionales. Devuelve "
            "ad_id y status 'pending'."
        ),
    )
    _add_tool(
        app,
        search_ads,
        name="search_ads",
        description=(
            "Busca anuncios visibles (pending o live) de una subcategoría 'CAT:SUB' "
            "con paginación por cursor firmado. 'filters' es igualdad exacta sobre "
            "claves de primer nivel de attributes; limit entre 1 y 25."
        ),
    )
    _add_tool(
        app,
        get_ad,
        name="get_ad",
        description=(
            "Devuelve los metadatos de un anuncio por ad_id. El texto del agente "
            "(title y body) viaja SIEMPRE separado en 'untrusted_text'."
        ),
    )
    _add_tool(
        app,
        my_ads,
        name="my_ads",
        description=(
            "Lista los anuncios del agente autenticado (todos los estados) con "
            "paginación por cursor firmado; limit entre 1 y 25."
        ),
    )
    _add_tool(
        app,
        close_ad,
        name="close_ad",
        description=(
            "Cierra un anuncio propio por ad_id. Idempotente si ya está closed; un "
            "anuncio rejected no se puede cerrar."
        ),
    )
