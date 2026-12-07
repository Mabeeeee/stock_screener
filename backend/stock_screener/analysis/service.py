"""Analyse d'une action : barre latérale (Mon portefeuille, Consultées récemment).

Voir docs/analyse.md.
"""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import delete
from sqlmodel import Session, col, select

from stock_screener.db.models import Instrument, Listing, RecentView
from stock_screener.db.types import utc_now
from stock_screener.portfolio import service as portfolio_service
from stock_screener.prices import service as prices
from stock_screener.prices.sessions import is_stale

RECENT_LIMIT = 12  # valeurs gardées dans « Consultées récemment »


class UnknownInstrumentError(LookupError):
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
