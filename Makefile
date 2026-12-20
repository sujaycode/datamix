.PHONY: setup dev-db dev-api dev-web up up-cloudflare down migrate bootstrap-admin test lint

setup:
	@test -f .env || (cp .env.example .env && echo "Created .env from .env.example — update APP_MASTER_KEY and POSTGRES_PASSWORD")
	uv sync --project backend
	npm --prefix frontend ci

dev-db:
	docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d db

dev-api:
	uv run --project backend uvicorn app.main:app --app-dir backend --reload --host 127.0.0.1 --port 8000

dev-web:
	npm --prefix frontend run dev

up:
	docker compose up --build -d

up-cloudflare:
	docker compose --profile cloudflare up --build -d

down:
	docker compose --profile cloudflare down

migrate:
	uv run --project backend alembic -c backend/alembic.ini upgrade head

bootstrap-admin:
	docker compose exec api python -m app.cli create-invite --role admin --max-uses 1 --ttl-hours 24

test:
	uv run --project backend pytest backend/tests -v
	npm --prefix frontend test

lint:
	uv run --project backend ruff check backend
	uv run --project backend mypy backend/app
	npm --prefix frontend run typecheck
