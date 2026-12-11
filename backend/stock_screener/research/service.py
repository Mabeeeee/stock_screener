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

from stock_screener.db.models import (
    FundamentalsFetch,
    FundamentalValue,
    FxBar,
    Instrument,
    Listing,
)
from stock_screener.db.types import utc_now
from stock_screener.domain import fundamentals as d
from stock_screener.domain import multiples as m
from stock_screener.domain.currency import BASE_CURRENCY, major_currency
from stock_screener.domain.enums import BarInterval
from stock_screener.prices import service as prices
from stock_screener.providers import fundamentals as f
from stock_screener.providers.fundamentals import (
    FiscalYear,
    FundamentalsError,
    FundamentalsProvider,
)

MAX_AGE = timedelta(days=7)
RETRY_AFTER = timedelta(minutes=15)
FX_MAX_GAP = timedelta(days=15)  # dernier taux de change accepté pour le cours actuel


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
class MarketOut:
    """Cours utilisé pour la colonne « Actuel » de la valorisation."""

    price: float  # devise de cotation
    price_currency: str | None
    as_of: datetime
    converted: bool  # cours converti dans la devise des comptes
    note: str | None  # valorisation impossible ou approximative : pourquoi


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
    # Valorisation (domain/multiples.py) : une valeur par exercice, et au dernier cours
    valuation: list[Row]
    valuation_current: dict[str, float | None]
    market: MarketOut | None  # None : aucun cours en cache


def _listing(session: Session, instrument_id: int) -> Listing | None:
    return session.exec(
        select(Listing).where(
            Listing.instrument_id == instrument_id, col(Listing.is_pricing).is_(True)
        )
    ).first()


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
    listing = _listing(session, instrument_id)
    ticker = listing.ticker if listing else None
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
    valuation, market = _valuation(session, listing, fetch.currency if fetch else None, years, now)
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
        not_applicable=list(d.NOT_APPLICABLE[profile]) + list(m.NOT_APPLICABLE[profile]),
        valuation=[
            Row(key, valuation.by_year[key], [False] * len(years)) for key in m.ROWS[profile]
        ],
        valuation_current={key: valuation.current[key] for key in m.ROWS[profile]},
        market=market,
    )


# --- Valorisation ----------------------------------------------------------------------


def _fx_series(session: Session, currencies: set[str]) -> dict[str, list[tuple[date, float]]]:
    out: dict[str, list[tuple[date, float]]] = {}
    for currency in currencies:
        rows = session.exec(
            select(FxBar.ts, FxBar.close)
            .where(FxBar.currency == currency, FxBar.interval == BarInterval.D1)
            .order_by(col(FxBar.ts))
        ).all()
        out[currency] = [(ts.date(), close) for ts, close in rows]
    return out


def _valuation(
    session: Session,
    listing: Listing | None,
    accounts_currency: str | None,
    years: list[FiscalYear],
    now: datetime,
) -> tuple[m.Multiples, MarketOut | None]:
    """Multiples par exercice (cours à la clôture) et au dernier cours, en devise des comptes."""
    empty = m.multiples(years, [None] * len(years), None)
    if listing is None or listing.id is None or not years:
        return empty, None
    quote = prices.latest_quote(session, listing.id, now)
    if quote is None:
        return empty, None

    daily = prices.load_bars(session, listing.id, BarInterval.D1)
    closes = [(b.ts.date(), b.close) for b in daily]
    quote_currency = listing.currency
    needed = {major_currency(c)[0] for c in (quote_currency, accounts_currency) if c} - {
        BASE_CURRENCY
    }
    converted = len({major_currency(c)[0] for c in (quote_currency, accounts_currency) if c}) > 1
    fx = _fx_series(session, needed if converted else set())

    def rate_on(day: date, gap: timedelta):
        return lambda currency: m.value_at(fx.get(currency, []), day, gap)

    year_prices = [
        m.convert(
            m.value_at(closes, y.period_end),
            quote_currency,
            accounts_currency,
            rate_on(y.period_end, m.MAX_PRICE_GAP),
        )
        for y in years
    ]
    current = m.convert(
        quote.price, quote_currency, accounts_currency, rate_on(now.date(), FX_MAX_GAP)
    )

    note = None
    if converted and current is None:
        pair = ", ".join(f"EUR/{c}" for c in sorted(needed))
        note = (
            f"Pas de taux de change {pair} en cache : la valorisation sera calculée "
            "après la prochaine mise à jour des cours."
        )
    elif years[-1].values.get(f.SHARES) is None:
        note = "Nombre d'actions non fourni par la source : capitalisation impossible."
    market = MarketOut(
        price=quote.price,
        price_currency=quote_currency,
        as_of=quote.as_of,
        converted=converted,
        note=note,
    )
    return m.multiples(years, year_prices, current), market
