"""Cours : dernier cours, barres pour les graphiques, rafraîchissement."""

from datetime import date, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel
from sqlmodel import Session, col, select

from stock_screener.api.deps import get_session
from stock_screener.db.models import Listing
from stock_screener.domain.bars import session_ts
from stock_screener.domain.enums import BarInterval
from stock_screener.prices import service
from stock_screener.prices.refresher import PriceRefresher, RefreshState
from stock_screener.prices.sessions import is_active

router = APIRouter(tags=["prices"])
SessionDep = Annotated[Session, Depends(get_session)]

# Un cours est « ancien » si sa place est en séance et qu'il a plus de 40 minutes :
# différé Yahoo (≈ 15 min) + barre de 5 min + cycle de 5 min, avec de la marge.
STALE_AFTER = timedelta(minutes=40)


# --- Rafraîchissement ------------------------------------------------------------------


def _refresher(request: Request) -> PriceRefresher:
    refresher = getattr(request.app.state, "refresher", None)
    if refresher is None:
        raise HTTPException(503, "Rafraîchissement des cours non démarré")
    return refresher


@router.get("/prices/status")
def refresh_status(request: Request) -> RefreshState:
    return _refresher(request).state()


@router.post("/prices/refresh", status_code=202)
def refresh_now(request: Request) -> RefreshState:
    """Lance une synchronisation complète, sans l'attendre : suivre `/prices/status`."""
    return _refresher(request).trigger()


# --- Dernier cours ---------------------------------------------------------------------


class QuoteOut(BaseModel):
    instrument_id: int
    listing_id: int | None
    ticker: str | None
    currency: str | None
    price: float | None  # None : aucun cours en cache (ou pas de cotation de référence)
    previous_close: float | None
    change: float | None  # en devise de cotation
    change_pct: float | None  # ratio : 0.0215 pour +2,15 %
    as_of: datetime | None
    stale: bool  # place en séance mais cours de plus de 40 minutes


def _parse_ids(raw: str) -> list[int]:
    try:
        return [int(part) for part in raw.split(",") if part.strip()]
    except ValueError as exc:
        raise HTTPException(422, f"Identifiants invalides : {raw!r}") from exc


@router.get("/quotes")
def quotes(
    request: Request,
    session: SessionDep,
    instrument_ids: Annotated[str, Query(description="Liste séparée par des virgules : 1,2,3")],
) -> list[QuoteOut]:
    ids = _parse_ids(instrument_ids)
    listings = {
        listing.instrument_id: listing
        for listing in session.exec(
            select(Listing).where(
                col(Listing.instrument_id).in_(ids), col(Listing.is_pricing).is_(True)
            )
        ).all()
    }
    now = request.app.state.clock()
    out = []
    for instrument_id in ids:
        listing = listings.get(instrument_id)
        quote = service.latest_quote(session, listing.id, now) if listing else None
        out.append(
            QuoteOut(
                instrument_id=instrument_id,
                listing_id=listing.id if listing else None,
                ticker=listing.ticker if listing else None,
                currency=listing.currency if listing else None,
                price=quote.price if quote else None,
                previous_close=quote.previous_close if quote else None,
                change=quote.change if quote else None,
                change_pct=quote.change_pct if quote else None,
                as_of=quote.as_of if quote else None,
                stale=bool(
                    listing
                    and listing.ticker  # sans ticker : jamais de cours, rien à signaler
                    and is_active(listing.mic, now)
                    and (quote is None or now - quote.as_of > STALE_AFTER)
                ),
            )
        )
    return out


# --- Barres ----------------------------------------------------------------------------


class BarOut(BaseModel):
    """Format de Lightweight Charts : `time` en secondes UTC (5 min) ou `YYYY-MM-DD`."""

    time: int | str
    open: float
    high: float
    low: float
    close: float
    volume: int | None


class BarsOut(BaseModel):
    listing_id: int
    ticker: str | None
    currency: str
    interval: BarInterval
    bars: list[BarOut]


@router.get("/listings/{listing_id}/bars")
def bars(
    session: SessionDep,
    listing_id: int,
    interval: BarInterval = BarInterval.D1,
    start: date | None = None,
) -> BarsOut:
    listing = session.get(Listing, listing_id)
    if listing is None:
        raise HTTPException(404, f"Cotation {listing_id} inconnue")
    cached = service.load_bars(
        session, listing_id, interval, start=session_ts(start) if start else None
    )
    intraday = interval is BarInterval.M5
    return BarsOut(
        listing_id=listing_id,
        ticker=listing.ticker,
        currency=listing.currency,
        interval=interval,
        bars=[
            BarOut(
                time=int(b.ts.timestamp()) if intraday else b.ts.date().isoformat(),
                open=b.open,
                high=b.high,
                low=b.low,
                close=b.close,
                volume=b.volume,
            )
            for b in cached
        ],
    )
