"""Ouverture de la base : migrations puis moteur SQLAlchemy configuré pour SQLite."""

from pathlib import Path

from sqlalchemy import Engine, event
from sqlmodel import create_engine

from stock_screener import config
from stock_screener.db.migrate import migrate


def open_database(path: Path | None = None) -> Engine:
    """Migre la base (créée si absente) et renvoie un moteur prêt à l'emploi."""
    path = config.database_path() if path is None else path
    migrate(path)
    engine = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def _configure(dbapi_conn, _record):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys = ON")  # désactivé par défaut dans SQLite
        cursor.execute("PRAGMA journal_mode = WAL")  # lectures pendant les écritures
        cursor.close()

    return engine
