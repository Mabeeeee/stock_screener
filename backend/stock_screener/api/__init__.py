"""API HTTP locale consommée par le frontend."""

from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from sqlalchemy import Engine

from stock_screener import __version__
from stock_screener.api import (
    analysis,
    imports,
    instruments,
    pockets,
    portfolio,
    prices,
    research,
    system,
    transactions,
)
from stock_screener.db.types import utc_now
from stock_screener.importers.service import PreviewStore
from stock_screener.prices.refresher import PriceRefresher
from stock_screener.providers.fundamentals import FundamentalsProvider
from stock_screener.providers.llm import LLMProvider
from stock_screener.providers.news import HttpGet, http_get
from stock_screener.providers.ollama import Ollama
from stock_screener.providers.prices import PriceProvider
from stock_screener.providers.yfinance_fundamentals import YFinanceFundamentals
from stock_screener.providers.yfinance_prices import YFinanceProvider
from stock_screener.referential import euronext
from stock_screener.referential.online import OnlineSearch, YahooSearch
from stock_screener.research.announcements import NewsSources, default_sources


def create_app(
    static_dir: Path | None = None,
    engine: Engine | None = None,
    online_search: OnlineSearch | None = None,
    fetch_euronext: Callable[[], str] = euronext.download,
    price_provider: PriceProvider | None = None,
    refresher: PriceRefresher | None = None,
    fundamentals_provider: FundamentalsProvider | None = None,
    news_sources: NewsSources | None = None,
    llm_provider: LLMProvider | None = None,
    document_get: HttpGet = http_get,
    clock: Callable[[], datetime] = utc_now,
) -> FastAPI:
    """Construit l'application FastAPI.

    `static_dir` : frontend buildé à servir à la racine (prod). En dev, Vite s'en charge.
    `engine` : base ouverte par `db.open_database` ; sans elle, les routes de données
    répondent 503. Les sources externes sont injectables (tests).
    `refresher` : rafraîchissement des cours déjà démarré (sans lui, ses routes répondent 503).
    """
    app = FastAPI(title="Stock Screener", version=__version__)
    app.state.engine = engine
    app.state.online_search = online_search or YahooSearch()
    app.state.fetch_euronext = fetch_euronext
    app.state.price_provider = price_provider or YFinanceProvider()
    app.state.refresher = refresher
    app.state.fundamentals_provider = fundamentals_provider or YFinanceFundamentals()
    app.state.news_sources = news_sources or default_sources()
    app.state.llm_provider = llm_provider or Ollama()  # analyse IA (docs/ia.md)
    app.state.document_get = document_get  # PDF des publications de résultats
    app.state.clock = clock  # heure courante (injectable en test)
    app.state.imports = PreviewStore()  # aperçus d'import en attente de validation
    app.include_router(system.router, prefix="/api")
    app.include_router(instruments.router, prefix="/api")
    app.include_router(prices.router, prefix="/api")
    app.include_router(portfolio.router, prefix="/api")
    app.include_router(transactions.router, prefix="/api")
    app.include_router(imports.router, prefix="/api")
    app.include_router(pockets.router, prefix="/api")
    app.include_router(analysis.router, prefix="/api")
    app.include_router(research.router, prefix="/api")

    if static_dir is not None and static_dir.is_dir():
        app.mount("/", StaticFiles(directory=static_dir, html=True), name="frontend")

    return app
