"""Lecture de la base pour les calculs du portefeuille (voir docs/calculs.md).

Tous les comptes sont additionnés : une valeur détenue sur le PEA et le CTO forme une seule
ligne, avec un PRU combiné. (Un filtre par compte est prévu plus tard.)
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from enum import StrEnum

from sqlmodel import Session, col, select

from stock_screener.db.models import FxBar, Instrument, Listing, Trade, Ttf
from stock_screener.db.types import utc_now
from stock_screener.domain.bars import Bar
from stock_screener.domain.currency import BASE_CURRENCY, major_currency
from stock_screener.domain.enums import BarInterval
from stock_screener.domain.performance import (
    Performance,
    Period,
    build_points,
    evaluate,
    period_start,
)
from stock_screener.domain.positions import (
    PARIS,
    TradeEvent,
    TtfEvent,
    paris_date,
)
from stock_screener.domain.valuation import (
    AccountEvents,
    PriceSource,
    availability,
    holdings_at,
    position_value,
    price_at,
)
from stock_screener.prices import service as prices
from stock_screener.prices.sessions import is_stale

_MARGIN = timedelta(days=15)  # cours chargés avant le début de la période (référence)


@dataclass(frozen=True)
class InstrumentInfo:
    instrument_id: int
    name: str
    listing: Listing | None  # cotation de référence


@dataclass
class Scope:
    """Ce dont les calculs ont besoin, pour un ensemble de valeurs."""

    accounts: dict[int, AccountEvents]
    instruments: dict[int, InstrumentInfo]
    sources: dict[int, PriceSource]
    daily_dates: set[date]
    intraday_instants: set[datetime]
    flow_dates: set[date]  # jours de transactions (heure de Paris)


# --- Chargement ------------------------------------------------------------------------


def load_scope(
    session: Session, instrument_ids: set[int] | None = None, since: datetime | None = None
) -> Scope:
    """Transactions, TTF et cours (depuis `since`, quotidien et 5 min) des valeurs voulues.

    Sans `instrument_ids` : toutes les valeurs qui ont des transactions.
    """
    trade_query = select(Trade)
    ttf_query = select(Ttf)
    if instrument_ids is not None:
        trade_query = trade_query.where(col(Trade.instrument_id).in_(instrument_ids))
        ttf_query = ttf_query.where(col(Ttf.instrument_id).in_(instrument_ids))
    trades = session.exec(trade_query).all()
    ttfs = session.exec(ttf_query).all()

    by_account: dict[int, tuple[list, list]] = defaultdict(lambda: ([], []))
    for t in trades:
        by_account[t.account_id][0].append(
            TradeEvent(
                t.id,
                t.instrument_id,
                t.kind,
                t.executed_at,
                t.quantity,
                t.net_eur,
                t.source_ref,
                t.date_known,
            )
        )
    for t in ttfs:
        by_account[t.account_id][1].append(TtfEvent(t.instrument_id, t.trade_date, t.amount_eur))
    accounts = {a: AccountEvents(tr, tt) for a, (tr, tt) in by_account.items()}

    ids = set(instrument_ids) if instrument_ids is not None else {t.instrument_id for t in trades}
    names = {
        i.id: i.name
        for i in session.exec(select(Instrument).where(col(Instrument.id).in_(ids))).all()
    }
    listings = {
        listing.instrument_id: listing
        for listing in session.exec(
            select(Listing).where(
                col(Listing.instrument_id).in_(ids), col(Listing.is_pricing).is_(True)
            )
        ).all()
    }
    instruments = {i: InstrumentInfo(i, names.get(i, "?"), listings.get(i)) for i in ids}

    sources: dict[int, PriceSource] = {}
    flow_dates = {paris_date(t.executed_at) for t in trades} | {t.trade_date for t in ttfs}
    daily_dates: set[date] = set(flow_dates)
    intraday_instants: set[datetime] = set()
    fx_cache: dict[str, list] = {}
    for iid, info in instruments.items():
        listing = info.listing
        if listing is None or listing.id is None:
            continue
        daily = prices.load_bars(session, listing.id, BarInterval.D1, start=since)
        intraday = prices.load_bars(session, listing.id, BarInterval.M5)
        series = availability(daily, intraday)
        daily_dates |= {b.ts.date() for b in daily}
        intraday_days = {b.ts.date() for b in intraday}
        intraday_instants |= {t for t, _ in series if t.date() in intraday_days}
        currency, divisor = major_currency(listing.currency)
        fx = None
        if currency != BASE_CURRENCY:
            if currency not in fx_cache:
                fx_cache[currency] = _fx_series(session, currency, since)
            fx = fx_cache[currency]
        sources[iid] = PriceSource(series, divisor, fx)
    return Scope(accounts, instruments, sources, daily_dates, intraday_instants, flow_dates)


def _fx_series(session: Session, currency: str, since: datetime | None):
    query = select(FxBar).where(FxBar.currency == currency)
    if since is not None:
        query = query.where(FxBar.ts >= since)
    rows = session.exec(query.order_by(col(FxBar.ts))).all()
    as_bar = {
        interval: [
            Bar(r.ts, r.close, r.close, r.close, r.close) for r in rows if r.interval == interval
        ]
        for interval in (BarInterval.D1, BarInterval.M5)
    }
    return availability(as_bar[BarInterval.D1], as_bar[BarInterval.M5])


# --- Performance -----------------------------------------------------------------------


def performance(
    session: Session,
    period: Period,
    instrument_ids: set[int] | None = None,
    now: datetime | None = None,
) -> Performance:
    """Courbe de performance d'une période (portefeuille, poche ou valeur)."""
    now = now or utc_now()
    today = now.astimezone(PARIS).date()
    since = datetime.combine(period_start(period, today), datetime.min.time(), tzinfo=PARIS)
    if period is Period.DAY:
        since = now - timedelta(days=10)
    scope = load_scope(session, instrument_ids, since=since - _MARGIN)
    return _evaluate(scope, period, now)


def _evaluate(scope: Scope, period: Period, now: datetime) -> Performance:
    points = build_points(period, now, scope.daily_dates, scope.intraday_instants, scope.flow_dates)
    return evaluate(points, scope.accounts, scope.sources)


# --- Vue d'ensemble --------------------------------------------------------------------


@dataclass(frozen=True)
class PositionLine:
    instrument_id: int
    name: str
    listing_id: int | None
    ticker: str | None
    currency: str | None
    quantity: Decimal
    pru_eur: Decimal | None
    cost_eur: Decimal
    price: float | None  # dernier cours, en devise de cotation (non converti)
    price_as_of: datetime | None
    stale: bool
    has_price: bool  # sinon : valorisée à son coût de revient
    value_eur: float
    weight: float  # ratio de la valeur totale
    unrealized_eur: float
    unrealized_pct: float | None
    day_gain_eur: float
    day_return_pct: float | None
    incomplete: bool  # historique de transactions incomplet (vente > détenu)
    anomalies: tuple[str, ...]


@dataclass(frozen=True)
class PortfolioSummary:
    value_eur: float
    cost_eur: Decimal
    unrealized_eur: float
    unrealized_pct: float | None
    day_gain_eur: float
    day_return_pct: float
    realized_eur: Decimal  # plus-values réalisées cumulées, positions soldées comprises
    positions: int
    missing_prices: int
    stale_prices: int
    incomplete: int


@dataclass(frozen=True)
class PortfolioView:
    summary: PortfolioSummary
    positions: list[PositionLine]


def portfolio(
    session: Session, now: datetime | None = None, instrument_ids: set[int] | None = None
) -> PortfolioView:
    """Positions ouvertes valorisées, triées par valeur décroissante, et totaux.

    `instrument_ids` : limiter à ces valeurs (une poche) ; les poids sont alors relatifs à
    leur total.
    """
    now = now or utc_now()
    scope = load_scope(session, instrument_ids, since=now - _MARGIN)
    held = holdings_at(scope.accounts, now)
    day = _evaluate(scope, Period.DAY, now)

    lines = []
    for iid, h in held.items():
        if not h.quantity:
            continue
        info = scope.instruments[iid]
        listing = info.listing
        source = scope.sources.get(iid)
        priced = price_at(source, [now]) if source else None
        price = priced.native[0] if priced else None
        price_eur = priced.eur[0] if priced else None
        quote = prices.latest_quote(session, listing.id, now) if listing and listing.id else None
        value = position_value(h.quantity, h.cost_eur, price_eur)
        has_price = price_eur is not None
        contribution = day.contributions.get(iid)
        lines.append(
            dict(
                instrument_id=iid,
                name=info.name,
                listing_id=listing.id if listing else None,
                ticker=listing.ticker if listing else None,
                currency=listing.currency if listing else None,
                quantity=h.quantity,
                pru_eur=h.pru,
                cost_eur=h.cost_eur,
                price=price,
                price_as_of=quote.as_of if quote else None,
                stale=bool(
                    listing and is_stale(listing.mic, listing.ticker, quote and quote.as_of, now)
                ),
                has_price=has_price,
                value_eur=value,
                unrealized_eur=value - float(h.cost_eur) if has_price else 0.0,
                unrealized_pct=(
                    value / float(h.cost_eur) - 1 if has_price and h.cost_eur > 0 else None
                ),
                day_gain_eur=contribution.gain_eur if contribution else 0.0,
                day_return_pct=contribution.return_pct if contribution else None,
                incomplete=h.incomplete,
                anomalies=h.anomalies,
            )
        )

    total = sum(line["value_eur"] for line in lines)
    positions = sorted(
        (
            PositionLine(**line, weight=line["value_eur"] / total if total else 0.0)
            for line in lines
        ),
        key=lambda p: p.value_eur,
        reverse=True,
    )
    cost = sum((h.cost_eur for h in held.values() if h.quantity), Decimal(0))
    priced_cost = sum((p.cost_eur for p in positions if p.has_price), Decimal(0))
    unrealized = sum(p.unrealized_eur for p in positions)
    summary = PortfolioSummary(
        value_eur=total,
        cost_eur=cost,
        unrealized_eur=unrealized,
        unrealized_pct=unrealized / float(priced_cost) if priced_cost > 0 else None,
        day_gain_eur=day.gain_eur,
        day_return_pct=day.return_pct,
        realized_eur=sum((h.realized_pnl_eur for h in held.values()), Decimal(0)),
        positions=len(positions),
        missing_prices=sum(1 for p in positions if not p.has_price),
        stale_prices=sum(1 for p in positions if p.stale),
        incomplete=sum(1 for p in positions if p.incomplete),
    )
    return PortfolioView(summary, positions)


# --- Mini-courbes ----------------------------------------------------------------------


class SparkRange(StrEnum):
    DAY = "day"
    MONTH = "month"


def sparklines(
    session: Session,
    spark_range: SparkRange,
    now: datetime | None = None,
    instrument_ids: set[int] | None = None,
) -> dict[int, list[float]]:
    """Cours (en devise de cotation) : dernière séance ou 1 mois.

    Sans `instrument_ids` : les positions ouvertes. Avec : ces valeurs, détenues ou non
    (valeurs suivies d'une poche).
    """
    now = now or utc_now()
    scope = load_scope(session, instrument_ids, since=now - timedelta(days=40))
    if instrument_ids is None:
        held = holdings_at(scope.accounts, now)
        wanted = [iid for iid, h in held.items() if h.quantity]
    else:
        wanted = sorted(scope.instruments)
    result = {}
    for iid in wanted:
        listing = scope.instruments[iid].listing
        if listing is None or listing.id is None or not listing.ticker:
            continue
        if spark_range is SparkRange.DAY:
            bars = prices.load_bars(session, listing.id, BarInterval.M5)
            last_day = bars[-1].ts.date() if bars else None
            closes = [b.close for b in bars if b.ts.date() == last_day]
        else:
            start = period_start(Period.MONTH, now.astimezone(PARIS).date())
            bars = prices.load_bars(session, listing.id, BarInterval.D1)
            closes = [b.close for b in bars if b.ts.date() >= start]
        result[iid] = closes
    return result
