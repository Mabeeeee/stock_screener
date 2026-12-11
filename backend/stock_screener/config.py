"""Chemins et réglages de l'application."""

import os
import sys
from pathlib import Path

APP_NAME = "StockScreener"
WINDOW_TITLE = "Portefeuille"

DEV_API_PORT = 8765
DEV_FRONTEND_URL = "http://127.0.0.1:5173"


def project_root() -> Path:
    """Racine du dépôt en dev, dossier d'extraction une fois packagé (PyInstaller)."""
    bundle = getattr(sys, "_MEIPASS", None)
    if bundle:
        return Path(bundle)
    return Path(__file__).resolve().parents[2]


def frontend_dir() -> Path:
    """Sources du frontend (dev)."""
    return project_root() / "frontend"


def frontend_dist() -> Path:
    """Frontend buildé, servi par FastAPI en prod."""
    return frontend_dir() / "dist"


def data_dir() -> Path:
    """Données utilisateur (base SQLite, cache…)."""
    path = Path.home() / "Library" / "Application Support" / APP_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def database_path() -> Path:
    """Base SQLite de l'utilisateur."""
    return data_dir() / "stock_screener.sqlite"


# --- Analyse IA (voir docs/ia.md) ------------------------------------------------------
# Modèle local servi par Ollama ; modifiables par variables d'environnement.
OLLAMA_HOST = os.environ.get("STOCK_SCREENER_OLLAMA_HOST", "http://localhost:11434")
LLM_MODEL = os.environ.get("STOCK_SCREENER_LLM_MODEL", "qwen3:30b")
LLM_CONTEXT = int(os.environ.get("STOCK_SCREENER_LLM_CONTEXT", "32768"))  # tokens
LLM_TEMPERATURE = float(os.environ.get("STOCK_SCREENER_LLM_TEMPERATURE", "0.2"))
