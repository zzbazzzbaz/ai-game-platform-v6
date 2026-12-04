.PHONY: db-migrate db-revision db-up db-down install dev-api dev-ui build lint

db-migrate:
	cd backend && uv run alembic upgrade head

db-revision:
	cd backend && uv run alembic revision --autogenerate -m "$(m)"

db-up:
	docker compose up -d

db-down:
	docker compose down

install:
	cd backend && uv sync
	cd frontend && npm install

dev-api: db-migrate
	cd backend && uv run uvicorn app.main:app --reload --port 8000

dev-ui:
	cd frontend && npm run dev

build:
	cd frontend && npm run build

lint:
	cd backend && uv run ruff check app
	cd frontend && npm run typecheck
