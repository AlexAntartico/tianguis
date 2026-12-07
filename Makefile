# Makefile de tianguis — comandos estándar.
# Uso local: crear/activar el entorno (`pip install -e ".[dev]"`) y luego `make <target>`.
# En CI (python:3.12) las herramientas ya están en PATH tras instalar las dependencias.

PYTHON ?= python
PYTEST ?= $(PYTHON) -m pytest
RUFF ?= ruff
MYPY ?= mypy

# Marcadores que conforman la suite obligatoria (ver AGENTS.md).
PYTEST_MARKERS := unit or integration or regression

# Docker Compose v2 o, si no está, podman-compose (el YAML es compatible).
COMPOSE ?= $(shell if command -v docker >/dev/null 2>&1 && docker compose version >/dev/null 2>&1; then printf 'docker compose'; elif command -v podman-compose >/dev/null 2>&1; then printf 'podman-compose'; else printf 'docker compose'; fi)

# `--wait` (esperar healthchecks) solo si el Compose instalado lo soporta.
# Se detecta por sondeo de la ayuda; si no está disponible se arranca sin
# esperar, pero NUNCA se enmascara un fallo de arranque o de salud.
COMPOSE_SUPPORTS_WAIT := $(shell $(COMPOSE) up --help 2>/dev/null | grep -q -- '--wait' && printf yes)

.DEFAULT_GOAL := help

.PHONY: help install lint format typecheck unit integration regression security load test coverage up down logs ps compose-config migrate seed issue-token check-leaks clean

help: ## Muestra esta ayuda
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[1m%-18s\033[0m %s\n", $$1, $$2}'

install: ## Instala el paquete y sus dependencias de desarrollo
	$(PYTHON) -m pip install -e ".[dev]"

lint: ## ruff + mypy estricto sobre src/ (bloquea el merge)
	$(RUFF) check .
	$(RUFF) format --check .
	$(MYPY) src

format: ## Aplica formato y arreglos automáticos de ruff
	$(RUFF) format .
	$(RUFF) check --fix .

typecheck: ## Solo mypy estricto sobre src/
	$(MYPY) src

unit: ## Pruebas unitarias (rápidas, sin red ni DB)
	$(PYTEST) -m unit

integration: ## Pruebas de integración (testcontainers y cliente MCP en memoria)
	$(PYTEST) -m integration

regression: ## Pruebas de regresión y snapshots
	$(PYTEST) -m regression

security: ## Pruebas de seguridad (Fase 5)
	$(PYTEST) -m security

load: ## Pruebas de carga (Fase 5; requiere `make up`; no corre en CI)
	$(PYTEST) -m load

test: ## Suite obligatoria completa (unit + integration + regression) con cobertura
	$(PYTEST) -m "$(PYTEST_MARKERS)" --cov --cov-report=term-missing --cov-report=xml

coverage: ## Suite obligatoria con reporte HTML además de terminal/XML
	$(PYTEST) -m "$(PYTEST_MARKERS)" --cov --cov-report=term-missing --cov-report=xml --cov-report=html

up: ## Levanta Postgres 16 + pgvector, Redis 7 y PgBouncer (falla si algo no sube)
ifeq ($(COMPOSE_SUPPORTS_WAIT),yes)
	$(COMPOSE) up -d --wait
else
	$(COMPOSE) up -d
endif

down: ## Apaga el stack de desarrollo
	$(COMPOSE) down --remove-orphans

logs: ## Sigue los logs del stack de desarrollo
	$(COMPOSE) logs -f

ps: ## Estado de los servicios del stack
	$(COMPOSE) ps

compose-config: ## Valida y muestra el docker-compose.yml resuelto
	$(COMPOSE) config

migrate: ## Aplica las migraciones de Alembic hasta head (requiere Postgres)
	$(PYTHON) -m alembic upgrade head

seed: ## Carga seeds/taxonomy.yaml en Postgres (idempotente; requiere `make migrate`)
	$(PYTHON) -m tianguis.db.seed

issue-token: ## Emite un token de agente nuevo (lo muestra una sola vez)
	$(PYTHON) -m tianguis.mcp_server.issue_token

check-leaks: ## Falla si el repo contiene rutas absolutas, usuarios, UUID u otros identificadores locales (excepciones en .leakignore)
	$(PYTHON) scripts/check_leaks.py

clean: ## Limpia artefactos locales de pruebas y cachés
	rm -rf .pytest_cache .mypy_cache .ruff_cache htmlcov coverage.xml .coverage
	find . -type d -name __pycache__ -not -path './.venv/*' -exec rm -rf {} +
