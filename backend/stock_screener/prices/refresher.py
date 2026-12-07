"""Rafraîchissement automatique des cours, dans un thread en arrière-plan.

- Au lancement (et sur demande, `trigger`) : toutes les valeurs suivies, marchés ouverts
  ou non (rattrape la clôture de la veille, un Mac resté éteint…).
- Ensuite, toutes les 5 minutes : seulement les cotations dont la place est active
  (voir `sessions.py`), et les taux de change de leurs devises. Rien hors séance.
- Une valeur suivie sans aucun cours est chargée sans attendre la séance (une seule
  tentative par lancement, pour ne pas marteler Yahoo avec un ticker sans données).
- La boucle se réveille chaque minute : au réveil du Mac, une mise à jour en retard est
  faite tout de suite.
- Une seule synchronisation à la fois. Un échec est gardé dans l'état ; on réessaie au
  cycle suivant, le cache n'est jamais vidé.
"""

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta

from sqlalchemy import Engine
from sqlmodel import Session

from stock_screener.db.types import utc_now
from stock_screener.prices import service
from stock_screener.prices.sessions import is_active
from stock_screener.providers.prices import PriceProvider

log = logging.getLogger(__name__)

REFRESH_EVERY = timedelta(minutes=5)
TICK_SECONDS = 60.0


@dataclass(frozen=True)
class RefreshState:
    pending: bool = True  # synchronisation complète demandée, pas encore commencée
    running: bool = False
    last_started_at: datetime | None = None
    last_success_at: datetime | None = None
    last_error: str | None = None  # dernière synchronisation : échec total ou exception
    failures: dict[str, str] = field(default_factory=dict)  # tickers en échec (dernière synchro)
    next_run_at: datetime | None = None  # None : aucune place suivie en séance
    open_markets: list[str] = field(default_factory=list)  # MIC des places suivies actives


class PriceRefresher:
    def __init__(
        self,
        engine: Engine,
        provider: PriceProvider,
        clock: Callable[[], datetime] = utc_now,
        every: timedelta = REFRESH_EVERY,
        tick_seconds: float = TICK_SECONDS,
    ):
        self._engine = engine
        self._provider = provider
        self._clock = clock
        self._every = every
        self._tick_seconds = tick_seconds
        self._full_requested = True  # synchronisation complète au lancement
        self._last_run: datetime | None = None
        self._tried_empty: set[int] = set()  # cotations sans cours déjà tentées
        self._sync_lock = threading.Lock()
        self._state_lock = threading.Lock()
        self._state = RefreshState()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    # --- Cycle de vie ------------------------------------------------------------------

    def start(self) -> None:
        self._thread = threading.Thread(target=self._loop, name="price-refresher", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread is not None:
            self._thread.join(timeout)

    def trigger(self) -> RefreshState:
        """Demande une synchronisation complète immédiate (ne l'attend pas)."""
        self._full_requested = True
        self._set_state(pending=True)
        self._wake.set()
        return self.state()

    def wake(self) -> None:
        """Passage de boucle immédiat, sans synchronisation complète : charge tout de suite
        une valeur suivie qui n'a encore aucun cours (fiche de l'Analyse)."""
        self._wake.set()

    def state(self) -> RefreshState:
        with self._state_lock:
            return self._state

    def _set_state(self, **changes) -> None:
        with self._state_lock:
            self._state = replace(self._state, **changes)

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.tick()
            except Exception:  # la boucle ne doit jamais mourir
                log.exception("Rafraîchissement des cours : erreur inattendue")
            self._wake.wait(self._tick_seconds)
            self._wake.clear()

    # --- Un passage de boucle ----------------------------------------------------------

    def tick(self, now: datetime | None = None) -> service.SyncReport | None:
        """Synchronise ce qui doit l'être maintenant ; None si rien à faire."""
        if not self._sync_lock.acquire(blocking=False):
            return None  # une synchronisation est déjà en cours
        try:
            return self._tick(now or self._clock())
        finally:
            self._sync_lock.release()

    def _tick(self, now: datetime) -> service.SyncReport | None:
        with Session(self._engine) as session:
            listings, _ = service.pricing_listings(session, service.tracked_instrument_ids(session))
            active = [listing for listing in listings if is_active(listing.mic, now)]
            full = self._full_requested
            due = self._last_run is None or now - self._last_run >= self._every

            if full:
                targets = listings
            else:
                ids = {listing.id for listing in listings} - self._tried_empty
                empty = service.listings_without_daily(session, ids)
                targets = [listing for listing in listings if listing.id in empty]
                if due:
                    targets += [listing for listing in active if listing.id not in empty]

            open_markets = sorted({listing.mic for listing in active})
            if not targets:
                self._set_state(
                    pending=False,
                    open_markets=open_markets,
                    next_run_at=self._next_run(active, now),
                )
                return None

            tickers = {listing.ticker for listing in targets}  # avant le commit (expiration)
            self._full_requested = False
            self._tried_empty |= {listing.id for listing in targets}
            if full or due:
                self._last_run = now
            self._set_state(pending=False, running=True, last_started_at=now)
            try:
                report = service.sync_listings(session, self._provider, targets, now=now)
            except Exception as exc:
                session.rollback()
                log.exception("Rafraîchissement des cours impossible")
                self._set_state(
                    running=False,
                    last_error=str(exc),
                    open_markets=open_markets,
                    next_run_at=self._next_run(active, now),
                )
                return None

        all_failed = bool(tickers) and tickers <= report.failures.keys()
        if report.failures:
            log.warning("Cours non mis à jour : %s", report.failures)
        self._set_state(
            running=False,
            failures=report.failures,
            last_error=(
                "Aucun cours récupéré : " + next(iter(report.failures.values()))
                if all_failed
                else None
            ),
            last_success_at=self.state().last_success_at if all_failed else now,
            open_markets=open_markets,
            next_run_at=self._next_run(active, now),
        )
        return report

    def _next_run(self, active: list, now: datetime) -> datetime | None:
        if not active:
            return None
        return (self._last_run or now) + self._every
