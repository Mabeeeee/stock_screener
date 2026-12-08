"""Santé financière d'une valeur : lecture de la source, cache en base, indicateurs.

- Les comptes ne changent que deux fois par an : ils sont relus au plus une fois par semaine
  (`MAX_AGE`), à l'ouverture de l'écran, ou à la demande (bouton « Actualiser »).
- Si la source ne répond pas, on garde le cache et on note l'erreur ; une nouvelle tentative
  automatique n'a lieu qu'après `RETRY_AFTER` (pas d'appel à chaque ouverture hors ligne).

Voir docs/recherche.md.
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy import delete
from sqlmodel import Session, col, select

from stock_screener.db.models import FundamentalsFetch, FundamentalValue, Instrument, Listing
from stock_screener.db.types import utc_now
from stock_screener.domain import fundamentals as d
from stock_screener.providers import fundamentals as f
from stock_screener.providers.fundamentals import (
    FiscalYear,
    FundamentalsError,
    FundamentalsProvider,
)

MAX_AGE = timedelta(days=7)
RETRY_AFTER = timedelta(minutes=15)


class UnknownInstrumentError(LookupError):
    pass


@dataclass(frozen=True)
class YearOut:
    period_end: date
    label: str  # « 2025 », « 2025/26 »


@dataclass(frozen=True)
class Row:
    """Une ligne du tableau : une valeur par exercice (None : non fournie ou non calculable)."""

    key: str
    values: list[float | None]
    estimated: list[bool]  # poste recalculé (montants seulement)


@dataclass(frozen=True)
class CagrOut:
    value: float
    years: int
    first: str  # libellés d'exercice
    last: str


@dataclass(frozen=True)
class Fundamentals:
    instrument_id: int
    name: str
    ticker: str | None
    # "ok" | "empty" (la source n'a rien) | "no_ticker" | "unavailable" (jamais lu, source muette)
    status: str
    profile: d.Profile
    sector: str | None
    industry: str | None
    currency: str | None  # devise des comptes
    source: str | None
    fetched_at: datetime | None  # dernière lecture réussie
    error: str | None  # dernière tentative en échec (on affiche alors le cache)
    years: list[YearOut]
    amounts: list[Row]
    ratios: list[Row]
    leverage: list[d.Leverage | None]  # lecture de dette nette / EBITDA, par exercice
    revenue_cagr: CagrOut | None
    not_applicable: list[str]


def _ticker(session: Session, instrument_id: int) -> str | None:
    listing = session.exec(
        select(Listing).where(
            Listing.instrument_id == instrument_id, col(Listing.is_pricing).is_(True)
        )
    ).first()
    return listing.ticker if listing else None


def _needs_fetch(fetch: FundamentalsFetch | None, ticker: str, now: datetime) -> bool:
    if fetch is None or fetch.ticker != ticker:
        return True
    if fetch.fetched_at is not None and now - fetch.fetched_at < MAX_AGE:
        return False
    return now - fetch.attempted_at >= RETRY_AFTER


def refresh(
    session: Session,
    provider: FundamentalsProvider,
    instrument_id: int,
    ticker: str,
    now: datetime,
) -> FundamentalsFetch:
    """Relit les comptes ; en cas d'échec, le cache est gardé et l'erreur notée."""
    fetch = session.get(FundamentalsFetch, instrument_id)
    if fetch is None:
        fetch = FundamentalsFetch(
            instrument_id=instrument_id, ticker=ticker, source=provider.name, attempted_at=now
        )
    fetch.attempted_at = now
    try:
        statements = provider.annual(ticker)
    except FundamentalsError as exc:
        if fetch.ticker != ticker:  # le cache est celui d'un autre ticker : inutilisable
            _clear(session, instrument_id)
            fetch.fetched_at = None
        fetch.ticker = ticker
        fetch.error = str(exc)
        session.add(fetch)
        session.commit()
        return fetch

    _clear(session, instrument_id)
    for year in statements.years:
        for metric, value in year.values.items():
            session.add(
                FundamentalValue(
                    instrument_id=instrument_id,
                    period_end=year.period_end,
                    metric=metric,
                    value=value,
                    estimated=metric in year.estimated,
                )
            )
    fetch.ticker = ticker
    fetch.source = provider.name
    fetch.currency = statements.currency
    fetch.sector = statements.sector
    fetch.industry = statements.industry
    fetch.fetched_at = now
    fetch.error = None
    session.add(fetch)
    session.commit()
    return fetch


def _clear(session: Session, instrument_id: int) -> None:
    session.exec(
        delete(FundamentalValue).where(col(FundamentalValue.instrument_id) == instrument_id)
    )


def _cached_years(session: Session, instrument_id: int) -> list[FiscalYear]:
    rows = session.exec(
        select(FundamentalValue)
        .where(FundamentalValue.instrument_id == instrument_id)
        .order_by(col(FundamentalValue.period_end))
    ).all()
    by_year: dict[date, tuple[dict[str, float], set[str]]] = {}
    for row in rows:
        values, estimated = by_year.setdefault(row.period_end, ({}, set()))
        values[row.metric] = row.value
        if row.estimated:
            estimated.add(row.metric)
    return [FiscalYear(day, v, frozenset(e)) for day, (v, e) in sorted(by_year.items())]


def fundamentals(
    session: Session,
    provider: FundamentalsProvider,
    instrument_id: int,
    now: datetime | None = None,
    force: bool = False,
) -> Fundamentals:
    """Santé financière d'une valeur, en relisant la source si le cache est trop vieux."""
    now = now or utc_now()
    instrument = session.get(Instrument, instrument_id)
    if instrument is None:
        raise UnknownInstrumentError(f"Valeur {instrument_id} inconnue")
    ticker = _ticker(session, instrument_id)
    fetch = session.get(FundamentalsFetch, instrument_id)
    if ticker is not None and (force or _needs_fetch(fetch, ticker, now)):
        fetch = refresh(session, provider, instrument_id, ticker, now)

    years = _cached_years(session, instrument_id) if fetch and fetch.fetched_at else []
    profile = d.profile_of(fetch.industry if fetch else None)
    if ticker is None:
        status = "no_ticker"
    elif fetch is None or fetch.fetched_at is None:
        status = "unavailable"
    else:
        status = "ok" if years else "empty"

    labels = [d.year_label(y.period_end) for y in years]
    all_ratios = d.ratios(years)
    cagr = d.revenue_cagr(years)
    return Fundamentals(
        instrument_id=instrument_id,
        name=instrument.name,
        ticker=ticker,
        status=status,
        profile=profile,
        sector=fetch.sector if fetch else None,
        industry=fetch.industry if fetch else None,
        currency=fetch.currency if fetch else None,
        source=fetch.source if fetch and fetch.fetched_at else None,
        fetched_at=fetch.fetched_at if fetch else None,
        error=fetch.error if fetch else None,
        years=[YearOut(y.period_end, label) for y, label in zip(years, labels, strict=True)],
        amounts=[
            Row(
                key,
                [y.values.get(key) for y in years],
                [key in y.estimated for y in years],
            )
            for key in d.AMOUNTS[profile]
        ],
        ratios=[Row(key, all_ratios[key], [False] * len(years)) for key in d.RATIOS[profile]],
        leverage=[
            d.leverage(y.values.get(f.NET_DEBT), y.values.get(f.EBITDA))
            if profile is d.Profile.INDUSTRIAL
            else None
            for y in years
        ],
        revenue_cagr=(
            CagrOut(
                cagr.value,
                cagr.years,
                d.year_label(cagr.first),
                d.year_label(cagr.last),
            )
            if cagr
            else None
        ),
        not_applicable=list(d.NOT_APPLICABLE[profile]),
    )
