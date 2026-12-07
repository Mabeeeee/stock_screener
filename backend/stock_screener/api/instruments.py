"""Référentiel des valeurs : recherche locale, recherche en ligne, mise à jour Euronext."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel
from sqlmodel import Session

from stock_screener.api.deps import get_session
from stock_screener.domain.enums import InstrumentKind
from stock_screener.referential import euronext, service
from stock_screener.referential.online import OnlineCandidate

router = APIRouter(tags=["instruments"])
SessionDep = Annotated[Session, Depends(get_session)]


@router.get("/instruments/search")
def search(
    session: SessionDep,
    q: Annotated[str, Query(max_length=100)],
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> list[service.SearchHit]:
    """Recherche instantanée dans le référentiel local (nom, ticker, ISIN)."""
    return service.search(session, q, limit)


@router.get("/instruments/search/online")
def search_online(
    request: Request,
    session: SessionDep,
    q: Annotated[str, Query(min_length=2, max_length=100)],
) -> list[service.OnlineHit]:
    """Recherche Yahoo, pour les valeurs absentes du référentiel (lente : ~1 s)."""
    try:
        return service.search_online(session, q, request.app.state.online_search)
    except Exception as exc:
        raise HTTPException(502, f"Recherche en ligne indisponible : {exc}") from exc


@router.get("/instruments/{instrument_id}")
def get_instrument(session: SessionDep, instrument_id: int) -> service.SearchHit:
    """Une valeur du référentiel, avec sa cotation de référence."""
    hit = service.get_hit(session, instrument_id)
    if hit is None:
        raise HTTPException(404, f"Valeur {instrument_id} inconnue")
    return hit


class AddOnline(BaseModel):
    symbol: str
    name: str
    exchange: str
    exchange_label: str = ""
    kind: InstrumentKind = InstrumentKind.STOCK
    isin: str | None = None  # uniquement si la recherche portait sur cet ISIN


@router.post("/instruments/from-online")
def add_from_online(request: Request, session: SessionDep, body: AddOnline) -> service.SearchHit:
    """Ajoute au référentiel une valeur choisie parmi les résultats en ligne."""
    candidate = OnlineCandidate(
        body.symbol, body.name, body.exchange, body.exchange_label or body.exchange, body.kind
    )
    try:
        return service.add_from_online(
            session, candidate, request.app.state.online_search, body.isin
        )
    except service.UnknownCurrencyError as exc:
        raise HTTPException(502, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/referential")
def status(session: SessionDep) -> service.ReferentialStatus:
    return service.referential_status(session)


class RefreshOut(BaseModel):
    instruments_created: int
    instruments_updated: int
    listings_created: int
    listings_updated: int
    conflicts: list[str]
    status: service.ReferentialStatus


@router.post("/referential/refresh")
def refresh(request: Request, session: SessionDep) -> RefreshOut:
    """Télécharge la liste Euronext et met à jour le référentiel (quelques secondes)."""
    try:
        rows = euronext.parse(request.app.state.fetch_euronext())
    except Exception as exc:
        raise HTTPException(502, f"Liste Euronext indisponible : {exc}") from exc
    result = service.refresh_from_euronext(session, rows)
    return RefreshOut(
        instruments_created=result.instruments_created,
        instruments_updated=result.instruments_updated,
        listings_created=result.listings_created,
        listings_updated=result.listings_updated,
        conflicts=result.conflicts,
        status=service.referential_status(session),
    )
