"""API HTTP locale consommée par le frontend."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from stock_screener import __version__
from stock_screener.api import system


def create_app(static_dir: Path | None = None) -> FastAPI:
    """Construit l'application FastAPI.

    `static_dir` : frontend buildé à servir à la racine (prod). En dev, Vite s'en charge.
    """
    app = FastAPI(title="Stock Screener", version=__version__)
    app.include_router(system.router, prefix="/api")

    if static_dir is not None and static_dir.is_dir():
        app.mount("/", StaticFiles(directory=static_dir, html=True), name="frontend")

    return app
