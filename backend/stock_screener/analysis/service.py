"""Analyse d'une action : barre latérale (Mon portefeuille, Consultées récemment) et fiche
d'une valeur (cours, séance, 52 semaines, volume moyen, position).

Voir docs/analyse.md.
"""

import math
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import delete
from sqlmodel import Session, col, select

from stock_screener.db.models import (
    Drawing,
    Instrument,
    Listing,
    Pocket,
    PocketMember,
    RecentView,
)
from stock_screener.db.types import utc_now
from stock_screener.domain.bars import Bar
from stock_screener.domain.chart import ChartData, chart_data
from stock_screener.domain.enums import BarInterval, DrawingKind, InstrumentKind
from stock_screener.domain.market import WEEKS_52, Extreme, SessionRange, market_stats
from stock_screener.domain.performance import Period
from stock_screener.domain.quotes import compute_quote
from stock_screener.portfolio import service as portfolio_service
from stock_screener.prices import service as prices
from stock_screener.prices.sessions import is_stale

RECENT_LIMIT = 12  # valeurs gardées dans « Consultées récemment »


class UnknownInstrumentError(LookupError):
    pass


class UnknownDrawingError(LookupError):
    pass


class DrawingError(ValueError):
    pass


@dataclass(frozen=True)
class SidebarLine:
    """Une valeur de la barre latérale : dernier cours et variation du jour."""

    instrument_id: int
    name: str
    ticker: str | None
    currency: str | None
    price: float | None  # devise de cotation ; None : aucun cours en cache
    day_change_pct: float | None  # ratio, en devise de cotation
    stale: bool
    held: bool


@dataclass(frozen=True)
class Sidebar:
    portfolio: list[SidebarLine]  # positions ouvertes, par valeur décroissante
    recent: list[SidebarLine]  # de la plus récente à la plus ancienne


def record_view(session: Session, instrument_id: int, now: datetime | None = None) -> None:
    """Note la consultation d'une valeur (en tête de liste) et borne la liste."""
    if session.get(Instrument, instrument_id) is None:
        raise UnknownInstrumentError(f"Valeur {instrument_id} inconnue")
    now = now or utc_now()
    view = session.get(RecentView, instrument_id)
    if view is None:
        session.add(RecentView(instrument_id=instrument_id, viewed_at=now))
    else:
        view.viewed_at = now
    session.flush()
    keep = select(RecentView.instrument_id).order_by(col(RecentView.viewed_at).desc())
    kept = session.exec(keep.limit(RECENT_LIMIT)).all()
    session.exec(delete(RecentView).where(col(RecentView.instrument_id).not_in(kept)))
    session.commit()


def clear_recent(session: Session) -> None:
    session.exec(delete(RecentView))
    session.commit()


def recent_ids(session: Session) -> list[int]:
    statement = select(RecentView.instrument_id).order_by(
        col(RecentView.viewed_at).desc(), col(RecentView.instrument_id)
    )
    return list(session.exec(statement.limit(RECENT_LIMIT)).all())


def sidebar(session: Session, now: datetime | None = None) -> Sidebar:
    now = now or utc_now()
    held = [p.instrument_id for p in portfolio_service.portfolio(session, now).positions]
    recent = recent_ids(session)
    held_set = set(held)
    lines = {iid: _line(session, iid, iid in held_set, now) for iid in {*held, *recent}}
    return Sidebar(portfolio=[lines[i] for i in held], recent=[lines[i] for i in recent])


def _line(session: Session, instrument_id: int, held: bool, now: datetime) -> SidebarLine:
    instrument = session.get(Instrument, instrument_id)
    listing = session.exec(
        select(Listing).where(
            Listing.instrument_id == instrument_id, col(Listing.is_pricing).is_(True)
        )
    ).first()
    quote = prices.latest_quote(session, listing.id, now) if listing and listing.id else None
    return SidebarLine(
        instrument_id=instrument_id,
        name=instrument.name if instrument else "?",
        ticker=listing.ticker if listing else None,
        currency=listing.currency if listing else None,
        price=quote.price if quote else None,
        day_change_pct=quote.change_pct if quote else None,
        stale=bool(listing and is_stale(listing.mic, listing.ticker, quote and quote.as_of, now)),
        held=held,
    )


# --- Fiche -----------------------------------------------------------------------------


@dataclass(frozen=True)
class SheetQuote:
    price: float  # devise de cotation
    previous_close: float | None
    change: float | None
    change_pct: float | None  # ratio
    as_of: datetime
    session: date
    stale: bool


@dataclass(frozen=True)
class SheetPosition:
    """Ma position sur la valeur (tous comptes) ; montants en euros."""

    quantity: Decimal
    pru_eur: Decimal | None
    cost_eur: Decimal
    value_eur: float
    has_price: bool
    unrealized_eur: float
    unrealized_pct: float | None
    day_gain_eur: float
    day_return_pct: float | None
    weight: float  # part du portefeuille
    incomplete: bool


@dataclass(frozen=True)
class PocketRef:
    id: int
    name: str


@dataclass(frozen=True)
class Sheet:
    instrument_id: int
    name: str
    isin: str | None
    kind: InstrumentKind
    listing_id: int | None
    ticker: str | None
    mic: str | None
    market: str | None
    currency: str | None
    tracked: bool  # cours tenus à jour par le rafraîchissement
    quote: SheetQuote | None  # None : aucun cours en cache (pas encore chargé, ou sans ticker)
    session: SessionRange | None  # séance du dernier cours
    high_52w: Extreme | None
    low_52w: Extreme | None
    avg_volume_3m: float | None
    volume_sessions: int
    position: SheetPosition | None  # None : non détenue
    realized_eur: Decimal  # plus-value réalisée sur la valeur (ventes passées)
    pockets: list[PocketRef]


def sheet(session: Session, instrument_id: int, now: datetime | None = None) -> Sheet:
    now = now or utc_now()
    instrument = session.get(Instrument, instrument_id)
    if instrument is None:
        raise UnknownInstrumentError(f"Valeur {instrument_id} inconnue")
    listing = session.exec(
        select(Listing).where(
            Listing.instrument_id == instrument_id, col(Listing.is_pricing).is_(True)
        )
    ).first()

    quote, stats = None, None
    if listing and listing.id:
        daily = prices.load_bars(session, listing.id, BarInterval.D1, start=now - WEEKS_52)
        intraday = prices.load_bars(
            session, listing.id, BarInterval.M5, start=now - prices.QUOTE_INTRADAY_WINDOW
        )
        raw = compute_quote(daily, intraday)
        if raw:
            quote = SheetQuote(
                price=raw.price,
                previous_close=raw.previous_close,
                change=raw.change,
                change_pct=raw.change_pct,
                as_of=raw.as_of,
                session=raw.session,
                stale=is_stale(listing.mic, listing.ticker, raw.as_of, now),
            )
        stats = market_stats(daily, intraday, raw.session if raw else None, now.date())

    line = next(
        (
            p
            for p in portfolio_service.portfolio(session, now).positions
            if p.instrument_id == instrument_id
        ),
        None,
    )
    own = portfolio_service.portfolio(session, now, {instrument_id}).summary
    pockets = session.exec(
        select(Pocket)
        .join(PocketMember, PocketMember.pocket_id == Pocket.id)
        .where(PocketMember.instrument_id == instrument_id)
        .order_by(col(Pocket.sort_order), col(Pocket.id))
    ).all()

    return Sheet(
        instrument_id=instrument_id,
        name=instrument.name,
        isin=instrument.isin,
        kind=instrument.kind,
        listing_id=listing.id if listing else None,
        ticker=listing.ticker if listing else None,
        mic=listing.mic if listing else None,
        market=listing.market if listing else None,
        currency=listing.currency if listing else None,
        tracked=instrument_id in prices.tracked_instrument_ids(session),
        quote=quote,
        session=stats.session if stats else None,
        high_52w=stats.high_52w if stats else None,
        low_52w=stats.low_52w if stats else None,
        avg_volume_3m=stats.avg_volume_3m if stats else None,
        volume_sessions=stats.volume_sessions if stats else 0,
        position=_position(line) if line else None,
        realized_eur=own.realized_eur,
        pockets=[PocketRef(id=p.id, name=p.name) for p in pockets],
    )


def _position(line: portfolio_service.PositionLine) -> SheetPosition:
    return SheetPosition(
        quantity=line.quantity,
        pru_eur=line.pru_eur,
        cost_eur=line.cost_eur,
        value_eur=line.value_eur,
        has_price=line.has_price,
        unrealized_eur=line.unrealized_eur,
        unrealized_pct=line.unrealized_pct,
        day_gain_eur=line.day_gain_eur,
        day_return_pct=line.day_return_pct,
        weight=line.weight,
        incomplete=line.incomplete,
    )


# --- Graphique -------------------------------------------------------------------------


@dataclass(frozen=True)
class Chart:
    instrument_id: int
    period: Period
    currency: str | None
    data: ChartData


def _pricing_listing(session: Session, instrument_id: int) -> Listing | None:
    if session.get(Instrument, instrument_id) is None:
        raise UnknownInstrumentError(f"Valeur {instrument_id} inconnue")
    return session.exec(
        select(Listing).where(
            Listing.instrument_id == instrument_id, col(Listing.is_pricing).is_(True)
        )
    ).first()


def chart(
    session: Session, instrument_id: int, period: Period, now: datetime | None = None
) -> Chart:
    """Barres et moyennes mobiles de la période (tout le cache quotidien sert aux moyennes)."""
    now = now or utc_now()
    listing = _pricing_listing(session, instrument_id)
    daily: list[Bar] = []
    intraday: list[Bar] = []
    if listing and listing.id:
        daily = prices.load_bars(session, listing.id, BarInterval.D1)
        if period in (Period.DAY, Period.WEEK):
            intraday = prices.load_bars(
                session, listing.id, BarInterval.M5, start=now - prices.INTRADAY_DEPTH
            )
    return Chart(
        instrument_id=instrument_id,
        period=period,
        currency=listing.currency if listing else None,
        data=chart_data(period, now, daily, intraday),
    )


# --- Tracés ----------------------------------------------------------------------------


def drawings(session: Session, instrument_id: int) -> list[Drawing]:
    _pricing_listing(session, instrument_id)  # 404 si la valeur n'existe pas
    return list(
        session.exec(
            select(Drawing).where(Drawing.instrument_id == instrument_id).order_by(col(Drawing.id))
        ).all()
    )


def _price(value: float | None, label: str) -> float:
    if value is None or not math.isfinite(value) or value <= 0:
        raise DrawingError(f"{label} : prix positif attendu")
    return value


def add_drawing(
    session: Session,
    instrument_id: int,
    kind: DrawingKind,
    p1: float,
    t1: int | None = None,
    t2: int | None = None,
    p2: float | None = None,
) -> Drawing:
    _pricing_listing(session, instrument_id)
    if kind is DrawingKind.HLINE:
        drawing = Drawing(instrument_id=instrument_id, kind=kind, p1=_price(p1, "Ligne"))
    else:
        if t1 is None or t2 is None:
            raise DrawingError("Ligne de tendance : deux instants attendus")
        if t1 == t2:
            raise DrawingError("Ligne de tendance : deux points à des instants différents")
        if t1 > t2:  # toujours de gauche à droite
            t1, t2, p1, p2 = t2, t1, p2, p1
        drawing = Drawing(
            instrument_id=instrument_id,
            kind=kind,
            t1=t1,
            p1=_price(p1, "Point 1"),
            t2=t2,
            p2=_price(p2, "Point 2"),
        )
    session.add(drawing)
    session.commit()
    session.refresh(drawing)
    return drawing


def delete_drawing(session: Session, drawing_id: int) -> None:
    drawing = session.get(Drawing, drawing_id)
    if drawing is None:
        raise UnknownDrawingError(f"Tracé {drawing_id} inconnu")
    session.delete(drawing)
    session.commit()


def clear_drawings(session: Session, instrument_id: int) -> int:
    _pricing_listing(session, instrument_id)
    statement = delete(Drawing).where(col(Drawing.instrument_id) == instrument_id)
    count = session.exec(statement).rowcount
    session.commit()
    return count
