"""Recherche avancée : santé financière d'une valeur (voir docs/recherche.md)."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlmodel import Session

from stock_screener.api.deps import get_session
from stock_screener.research import service
from stock_screener.research.service import Fundamentals, UnknownInstrumentError

router = APIRouter(tags=["research"])
SessionDep = Annotated[Session, Depends(get_session)]


def _fundamentals(request: Request, session: Session, instrument_id: int, force: bool):
    try:
        return service.fundamentals(
            session,
            request.app.state.fundamentals_provider,
            instrument_id,
            now=request.app.state.clock(),
            force=force,
        )
    except UnknownInstrumentError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.get("/research/instruments/{instrument_id}/fundamentals")
def fundamentals(request: Request, session: SessionDep, instrument_id: int) -> Fundamentals:
    """Comptes annuels et indicateurs ; relus à la source si le cache a plus de 7 jours."""
    return _fundamentals(request, session, instrument_id, force=False)


@router.post("/research/instruments/{instrument_id}/fundamentals/refresh")
def refresh_fundamentals(request: Request, session: SessionDep, instrument_id: int) -> Fundamentals:
    """Relit les comptes à la source tout de suite (bouton « Actualiser »)."""
    return _fundamentals(request, session, instrument_id, force=True)
