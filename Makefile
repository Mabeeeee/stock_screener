.PHONY: install dev run serve test test-front test-network prices lint format check build-front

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

test:           ## tests Python (backend) et Vitest (fonctions du frontend)
	uv run pytest
	cd frontend && npm test

test-front:     ## Vitest seul
	cd frontend && npm test

test-network:   ## tests sur les vrais services (Yahoo), hors `make check`
	uv run pytest -m network

prices:         ## synchronise les cours dans ta base : make prices [TICKERS="EL.PA NVDA"]
	uv run python -m stock_screener.prices $(TICKERS)

lint:
	uv run ruff check
	uv run ruff format --check
	cd frontend && npm run check

format:
	uv run ruff format
	uv run ruff check --fix

check: lint test ## tout ce qui doit passer avant un commit
