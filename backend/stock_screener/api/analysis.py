"""Analyse d'une action : barre latérale, valeurs consultées récemment."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlmodel import Session

from stock_screener.analysis import service
from stock_screener.analysis.service import Sheet, Sidebar, UnknownInstrumentError
from stock_screener.api.deps import get_session

router = APIRouter(tags=["analysis"])
SessionDep = Annotated[Session, Depends(get_session)]


@router.get("/analysis/sidebar")
def sidebar(request: Request, session: SessionDep) -> Sidebar:
    """Mon portefeuille (positions ouvertes) et Consultées récemment, avec le dernier cours."""
    return service.sidebar(session, now=request.app.state.clock())


class ViewIn(BaseModel):
    instrument_id: int


@router.post("/analysis/recent", status_code=204)
def record_view(request: Request, session: SessionDep, body: ViewIn) -> None:
    """Note l'ouverture de la fiche d'une valeur (en tête des consultées récemment).

    La valeur devient suivie : le rafraîchissement est réveillé pour charger ses cours
    tout de suite si elle n'en a pas encore.
    """
    try:
        service.record_view(session, body.instrument_id, now=request.app.state.clock())
    except UnknownInstrumentError as exc:
        raise HTTPException(404, str(exc)) from exc
    refresher = getattr(request.app.state, "refresher", None)
    if refresher is not None:
        refresher.wake()


class SheetResponse(BaseModel):
    sheet: Sheet
    # Dernière synchronisation en échec pour ce ticker (ticker inconnu de Yahoo…), sinon None
    price_error: str | None = None


@router.get("/analysis/instruments/{instrument_id}")
def sheet(request: Request, session: SessionDep, instrument_id: int) -> SheetResponse:
    """Fiche d'une valeur : cours, séance, 52 semaines, volume moyen, ma position, poches."""
    try:
        data = service.sheet(session, instrument_id, now=request.app.state.clock())
    except UnknownInstrumentError as exc:
        raise HTTPException(404, str(exc)) from exc
    refresher = getattr(request.app.state, "refresher", None)
    failures = refresher.state().failures if refresher is not None else {}
    return SheetResponse(sheet=data, price_error=failures.get(data.ticker or ""))


@router.delete("/analysis/recent", status_code=204)
def clear_recent(session: SessionDep) -> None:
    service.clear_recent(session)
