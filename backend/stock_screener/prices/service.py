"""Synchronisation du cache des cours (`price_bar`) et des taux de change (`fx_bar`).

Principes (détaillés dans docs/cours.md) :
- **incrémental** : on repart des 2 dernières barres en cache (la dernière, celle de la
  séance en cours, change jusqu'à la clôture) et on écrase ce qui existe ;
- **profondeur** au premier chargement : 5 ans en quotidien (ou depuis la première
  transaction si elle est plus ancienne), 7 jours en 5 minutes ; le 5 minutes de plus de
  10 jours est purgé ;
- **ajustements** (divisions d'actions) : Yahoo réajuste tout l'historique. Si une barre
  quotidienne déjà close a changé de plus de 1 %, on vide le cache de la cotation et on
  recharge tout ;
- un échec ne vide jamais le cache : on continue avec ce qu'on a (hors ligne compris).
"""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import delete, func
from sqlalchemy.dialects.sqlite import insert
from sqlmodel import Session, col, select

from stock_screener.db.models import (
    FundamentalsFetch,
    FxBar,
    Listing,
    PocketMember,
    PriceBar,
    RecentView,
    Trade,
)
from stock_screener.db.types import utc_now
from stock_screener.domain.bars import Bar, weekly_from_daily
from stock_screener.domain.currency import BASE_CURRENCY, fx_ticker, major_currency
from stock_screener.domain.enums import BarInterval
from stock_screener.domain.quotes import Quote, compute_quote
from stock_screener.providers.prices import FetchResult, PriceProvider

DAILY_DEPTH = timedelta(days=5 * 366)
INTRADAY_DEPTH = timedelta(days=7)
INTRADAY_RETENTION = timedelta(days=10)
OVERLAP_BARS = 2
ADJUSTMENT_TOLERANCE = 0.01  # écart relatif sur une barre close au-delà duquel on recharge
_CHUNK = 500  # lignes par INSERT (limite de variables SQLite)


@dataclass
class SyncReport:
    bars_written: int = 0
    fx_bars_written: int = 0
    failures: dict[str, str] = field(default_factory=dict)  # ticker -> message
    reloaded: list[str] = field(default_factory=list)  # historique rechargé (division…)
    unpriced: list[int] = field(default_factory=list)  # instruments sans ticker de cotation
    purged: int = 0


# --- Quoi synchroniser -----------------------------------------------------------------


def tracked_instrument_ids(session: Session) -> set[int]:
    """Valeurs à suivre : celles qui ont des transactions (soldées comprises, pour
    l'historique de performance), celles qui sont dans une poche et celles consultées
    récemment dans l'Analyse (12 au plus, voir docs/analyse.md)."""
    traded = session.exec(select(Trade.instrument_id).distinct()).all()
    pocketed = session.exec(select(PocketMember.instrument_id).distinct()).all()
    viewed = session.exec(select(RecentView.instrument_id)).all()
    return set(traded) | set(pocketed) | set(viewed)


def pricing_listings(session: Session, instrument_ids: set[int]) -> tuple[list[Listing], list[int]]:
    """Cotations de référence avec ticker, et instruments qui n'en ont pas."""
    listings = session.exec(
        select(Listing).where(
            col(Listing.instrument_id).in_(instrument_ids),
            col(Listing.is_pricing).is_(True),
            col(Listing.ticker).is_not(None),
        )
    ).all()
    priced = {listing.instrument_id for listing in listings}
    return list(listings), sorted(instrument_ids - priced)


# --- Stockage --------------------------------------------------------------------------


class _PriceStore:
    """Barres d'une cotation dans `price_bar`."""

    def __init__(self, listing_id: int):
        self.listing_id = listing_id

    def _where(self, interval: BarInterval):
        return (PriceBar.listing_id == self.listing_id, PriceBar.interval == interval)

    def last_bars(self, session: Session, interval: BarInterval) -> list[tuple[datetime, float]]:
        rows = session.exec(
            select(PriceBar.ts, PriceBar.close)
            .where(*self._where(interval))
            .order_by(col(PriceBar.ts).desc())
            .limit(OVERLAP_BARS)
        ).all()
        return [(ts, close) for ts, close in rows]

    def upsert(self, session: Session, interval: BarInterval, bars: list[Bar]) -> int:
        rows = [
            dict(
                listing_id=self.listing_id,
                interval=interval,
                ts=b.ts,
                open=b.open,
                high=b.high,
                low=b.low,
                close=b.close,
                volume=b.volume,
            )
            for b in bars
        ]
        keys = ["listing_id", "interval", "ts"]
        return _upsert(session, PriceBar, rows, keys, ["open", "high", "low", "close", "volume"])

    def reset(self, session: Session) -> None:
        session.execute(delete(PriceBar).where(PriceBar.listing_id == self.listing_id))


class _FxStore:
    """Taux EUR/devise dans `fx_bar`."""

    def __init__(self, currency: str):
        self.currency = currency

    def last_bars(self, session: Session, interval: BarInterval) -> list[tuple[datetime, float]]:
        rows = session.exec(
            select(FxBar.ts, FxBar.close)
            .where(FxBar.currency == self.currency, FxBar.interval == interval)
            .order_by(col(FxBar.ts).desc())
            .limit(OVERLAP_BARS)
        ).all()
        return [(ts, close) for ts, close in rows]

    def upsert(self, session: Session, interval: BarInterval, bars: list[Bar]) -> int:
        rows = [
            dict(currency=self.currency, interval=interval, ts=b.ts, close=b.close) for b in bars
        ]
        return _upsert(session, FxBar, rows, ["currency", "interval", "ts"], ["close"])

    def reset(self, session: Session) -> None:
        session.execute(delete(FxBar).where(FxBar.currency == self.currency))


def _upsert(session: Session, model, rows: list[dict], keys: list[str], values: list[str]) -> int:
    for i in range(0, len(rows), _CHUNK):
        stmt = insert(model).values(rows[i : i + _CHUNK])
        stmt = stmt.on_conflict_do_update(
            index_elements=keys, set_={name: stmt.excluded[name] for name in values}
        )
        session.execute(stmt)
    return len(rows)


@dataclass
class _Series:
    ticker: str
    store: _PriceStore | _FxStore
    full_start: datetime  # début de l'historique au premier chargement
    is_fx: bool = False


# --- Synchronisation -------------------------------------------------------------------


def sync_tracked(
    session: Session, provider: PriceProvider, now: datetime | None = None
) -> SyncReport:
    """Synchronise toutes les valeurs suivies (voir `tracked_instrument_ids`)."""
    listings, unpriced = pricing_listings(session, tracked_instrument_ids(session))
    report = sync_listings(session, provider, listings, now)
    report.unpriced = unpriced
    return report


def sync_listings(
    session: Session,
    provider: PriceProvider,
    listings: list[Listing],
    now: datetime | None = None,
) -> SyncReport:
    """Met à jour le quotidien puis le 5 minutes des cotations, et les taux de change utiles.

    Valide la transaction à la fin ; les échecs sont dans le compte rendu.
    """
    now = now or utc_now()
    report = SyncReport()
    first_trades = _first_trade_by_instrument(session)

    def full_start(instrument_id: int | None) -> datetime:
        start = now - DAILY_DEPTH
        first = first_trades.get(instrument_id) if instrument_id is not None else None
        return min(start, first) if first else start

    series = [
        _Series(listing.ticker, _PriceStore(listing.id), full_start(listing.instrument_id))
        for listing in listings
        if listing.ticker and listing.id is not None
    ]
    fx_start = min([s.full_start for s in series], default=now - DAILY_DEPTH)
    currencies = sorted(
        (
            {major_currency(listing.currency)[0] for listing in listings}
            | _accounts_currencies(session, {listing.instrument_id for listing in listings})
        )
        - {BASE_CURRENCY}
    )
    series += [_Series(fx_ticker(c), _FxStore(c), fx_start, is_fx=True) for c in currencies]

    _sync_daily(session, provider, series, report)
    _sync_intraday(session, provider, series, now, report)
    report.purged = _purge_intraday(session, now)
    session.commit()
    return report


def _accounts_currencies(session: Session, instrument_ids: set[int]) -> set[str]:
    """Devises des comptes (Recherche avancée) : leur taux sert à la valorisation quand elles
    diffèrent de la devise de cotation (comptes en USD d'une valeur cotée en euros…)."""
    rows = session.exec(
        select(FundamentalsFetch.currency)
        .where(col(FundamentalsFetch.instrument_id).in_(instrument_ids))
        .distinct()
    ).all()
    return {major_currency(c)[0] for c in rows if c}


def _sync_daily(session, provider, series: list[_Series], report: SyncReport) -> None:
    starts, cached = {}, {}
    for s in series:
        last = s.store.last_bars(session, BarInterval.D1)
        cached[s.ticker] = last
        starts[s.ticker] = last[-1][0] if last else s.full_start
    result = _fetch_grouped(provider, BarInterval.D1, starts)

    to_reload = []
    for s in series:
        bars = result.bars.get(s.ticker)
        if bars is None:
            continue
        if not s.is_fx and _was_adjusted(cached[s.ticker], bars):
            s.store.reset(session)
            to_reload.append(s)
            continue
        _record(report, s, s.store.upsert(session, BarInterval.D1, bars))
    _merge_errors(report, result)

    if to_reload:  # division d'actions ou correction : tout l'historique a changé
        report.reloaded += [s.ticker for s in to_reload]
        result = _fetch_grouped(
            provider, BarInterval.D1, {s.ticker: s.full_start for s in to_reload}
        )
        for s in to_reload:
            if s.ticker in result.bars:
                _record(report, s, s.store.upsert(session, BarInterval.D1, result.bars[s.ticker]))
        _merge_errors(report, result)


def _sync_intraday(session, provider, series: list[_Series], now: datetime, report) -> None:
    starts = {}
    for s in series:
        last = s.store.last_bars(session, BarInterval.M5)
        starts[s.ticker] = last[-1][0] if last else now - INTRADAY_DEPTH
    result = _fetch_grouped(provider, BarInterval.M5, starts)
    for s in series:
        if s.ticker in result.bars:
            _record(report, s, s.store.upsert(session, BarInterval.M5, result.bars[s.ticker]))
    _merge_errors(report, result)


def _fetch_grouped(provider, interval: BarInterval, starts: dict[str, datetime]) -> FetchResult:
    """Un appel groupé par jour de départ, depuis le plus ancien départ du groupe.

    En pratique : un appel pour les mises à jour, un pour les premiers chargements. Refaire
    quelques barres de trop ne coûte rien : elles sont écrasées.
    """
    groups: dict[datetime, list[str]] = defaultdict(list)
    for ticker, start in starts.items():
        groups[_day(start)].append(ticker)
    merged = FetchResult()
    for _, tickers in sorted(groups.items()):
        start = min(starts[t] for t in tickers)
        if interval is BarInterval.D1:
            start = _day(start)
        result = provider.history(tickers, interval, start)
        merged.bars.update(result.bars)
        merged.errors.update(result.errors)
    return merged


def _day(moment: datetime) -> datetime:
    return moment.replace(hour=0, minute=0, second=0, microsecond=0)


def _was_adjusted(cached: list[tuple[datetime, float]], fetched: list[Bar]) -> bool:
    """Une barre close déjà en cache (l'avant-dernière) a-t-elle changé ?"""
    if len(cached) < OVERLAP_BARS:
        return False
    ts, old_close = cached[-1]  # la plus ancienne des deux : séance terminée
    new = next((b for b in fetched if b.ts == ts), None)
    if new is None or not old_close:
        return False
    return abs(new.close / old_close - 1) > ADJUSTMENT_TOLERANCE


def _record(report: SyncReport, s: _Series, count: int) -> None:
    if s.is_fx:
        report.fx_bars_written += count
    else:
        report.bars_written += count


def _merge_errors(report: SyncReport, result: FetchResult) -> None:
    report.failures.update(result.errors)


def _purge_intraday(session: Session, now: datetime) -> int:
    cutoff = now - INTRADAY_RETENTION
    purged = 0
    for model in (PriceBar, FxBar):
        purged += session.execute(
            delete(model).where(model.interval == BarInterval.M5, model.ts < cutoff)
        ).rowcount
    return purged


def _first_trade_by_instrument(session: Session) -> dict[int, datetime]:
    rows = session.exec(
        select(Trade.instrument_id, func.min(Trade.executed_at)).group_by(Trade.instrument_id)
    ).all()
    return {instrument_id: first for instrument_id, first in rows if first}


# --- Lecture ---------------------------------------------------------------------------


def load_bars(
    session: Session, listing_id: int, interval: BarInterval, start: datetime | None = None
) -> list[Bar]:
    """Barres en cache d'une cotation ; l'hebdo est calculé à partir du quotidien."""
    source = BarInterval.D1 if interval is BarInterval.W1 else interval
    query = select(PriceBar).where(PriceBar.listing_id == listing_id, PriceBar.interval == source)
    if start is not None:
        query = query.where(PriceBar.ts >= start)
    rows = session.exec(query.order_by(col(PriceBar.ts))).all()
    bars = [Bar(r.ts, r.open, r.high, r.low, r.close, r.volume) for r in rows]
    return weekly_from_daily(bars) if interval is BarInterval.W1 else bars


def quotes_as_of(session: Session) -> datetime | None:
    """Horodatage des derniers cours en cache : dernière barre 5 min, sinon dernière séance."""
    for interval in (BarInterval.M5, BarInterval.D1):
        latest = session.exec(
            select(func.max(PriceBar.ts)).where(PriceBar.interval == interval)
        ).one()
        if latest:
            return latest
    return None


def listings_without_daily(session: Session, listing_ids: set[int]) -> set[int]:
    """Cotations qui n'ont encore aucune barre quotidienne en cache."""
    cached = session.exec(
        select(PriceBar.listing_id)
        .where(col(PriceBar.listing_id).in_(listing_ids), PriceBar.interval == BarInterval.D1)
        .distinct()
    ).all()
    return listing_ids - set(cached)


QUOTE_DAILY_WINDOW = timedelta(days=15)  # assez pour trouver la séance précédente
QUOTE_INTRADAY_WINDOW = timedelta(days=4)


def latest_quote(session: Session, listing_id: int, now: datetime | None = None) -> Quote | None:
    """Dernier cours et variation du jour d'une cotation, à partir du cache."""
    now = now or utc_now()
    daily = load_bars(session, listing_id, BarInterval.D1, start=now - QUOTE_DAILY_WINDOW)
    intraday = load_bars(session, listing_id, BarInterval.M5, start=now - QUOTE_INTRADAY_WINDOW)
    return compute_quote(daily, intraday)
