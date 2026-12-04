.PHONY: install dev run serve test lint format check build-front

install:        ## dépendances Python + frontend
	uv sync
	cd frontend && npm install

dev:            ## app en mode dev (Vite + hot reload)
	uv run stock-screener --dev

run: build-front ## app comme en prod (frontend buildé)
	uv run stock-screener

serve: build-front ## serveur seul, à ouvrir dans un navigateur
	uv run stock-screener --no-window

build-front:
	cd frontend && npm run build

test:
	uv run pytest

lint:
	uv run ruff check
	uv run ruff format --check
	cd frontend && npm run check

format:
	uv run ruff format
	uv run ruff check --fix

check: lint test ## tout ce qui doit passer avant un commit
