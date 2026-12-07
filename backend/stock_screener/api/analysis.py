"""Analyse d'une action : barre latérale, valeurs consultées récemment."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlmodel import Session

from stock_screener.analysis import service
from stock_screener.analysis.service import Sidebar, UnknownInstrumentError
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
    """Note l'ouverture de la fiche d'une valeur (en tête des consultées récemment)."""
    try:
        service.record_view(session, body.instrument_id, now=request.app.state.clock())
    except UnknownInstrumentError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.delete("/analysis/recent", status_code=204)
def clear_recent(session: SessionDep) -> None:
    service.clear_recent(session)
