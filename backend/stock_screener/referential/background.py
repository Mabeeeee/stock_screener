"""Mise à jour automatique du référentiel au lancement de l'application."""

import logging
import threading

from sqlalchemy import Engine
from sqlmodel import Session

from stock_screener.referential import euronext, service

log = logging.getLogger(__name__)


def refresh_if_stale(engine: Engine) -> None:
    """Télécharge la liste Euronext si elle date de plus de 30 jours (ou n'existe pas).

    Hors ligne ou si Euronext change son format : on journalise et on continue avec le
    référentiel existant ; la recherche en ligne reste disponible.
    """
    try:
        with Session(engine) as session:
            if not service.needs_refresh(session):
                return
            result = service.refresh_from_euronext(session, euronext.parse(euronext.download()))
            log.info(
                "Référentiel Euronext : %d valeurs créées, %d mises à jour",
                result.instruments_created,
                result.instruments_updated,
            )
    except Exception:
        log.exception("Mise à jour du référentiel Euronext impossible")


def start_refresh_if_stale(engine: Engine) -> threading.Thread:
    thread = threading.Thread(target=refresh_if_stale, args=(engine,), daemon=True)
    thread.start()
    return thread
