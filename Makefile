COMPOSE ?= docker compose

.PHONY: help install dev-api dev-web lint format typecheck test check eval up down

help:
	@grep -E '^[a-z-]+:' Makefile | cut -d: -f1

install:
	cd backend && uv sync
	cd web && pnpm install
	uv run --project backend pre-commit install

dev-api:
	cd backend && uv run uvicorn app.main:app --reload --port 8000

dev-web:
	cd web && pnpm dev

lint:
	cd backend && uv run ruff check .
	cd web && pnpm lint

format:
	cd backend && uv run ruff format .
	cd web && pnpm format

typecheck:
	cd backend && uv run mypy
	cd web && pnpm typecheck

test:
	cd backend && uv run pytest
	cd web && pnpm test:coverage

check:
	cd backend && uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest
	cd web && pnpm check

eval:
	cd backend && uv run python -m evaluation

up:
	$(COMPOSE) up --build

down:
	$(COMPOSE) down
