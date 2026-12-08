"""Recherche avancée : santé financière (docs/recherche.md) et annonces (docs/annonces.md)."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlmodel import Session

from stock_screener.api.deps import get_session
from stock_screener.research import announcements as news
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


# --- Annonces (voir docs/annonces.md) ---------------------------------------------------


def _announcements(request: Request, session: Session, instrument_id: int, force: bool):
    try:
        return news.announcements(
            session,
            request.app.state.news_sources,
            instrument_id,
            now=request.app.state.clock(),
            force=force,
        )
    except news.UnknownInstrumentError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.get("/research/instruments/{instrument_id}/announcements")
def announcements(request: Request, session: SessionDep, instrument_id: int) -> news.Announcements:
    """Annonces des 6 derniers mois ; chaque source est relue si son cache a plus d'une heure."""
    return _announcements(request, session, instrument_id, force=False)


@router.post("/research/instruments/{instrument_id}/announcements/refresh")
def refresh_announcements(
    request: Request, session: SessionDep, instrument_id: int
) -> news.Announcements:
    """Relit toutes les sources tout de suite (bouton « Actualiser »)."""
    return _announcements(request, session, instrument_id, force=True)


class PressNameIn(BaseModel):
    name: str | None = None  # vide ou None : nom déduit de celui de la valeur


@router.put("/research/instruments/{instrument_id}/press-name")
def set_press_name(
    request: Request, session: SessionDep, instrument_id: int, body: PressNameIn
) -> news.Announcements:
    """Change le nom recherché dans la presse, puis relit la presse."""
    if body.name is not None and len(body.name) > 80:
        raise HTTPException(422, "Nom trop long (80 caractères au plus)")
    try:
        return news.set_press_name(
            session,
            request.app.state.news_sources,
            instrument_id,
            body.name,
            now=request.app.state.clock(),
        )
    except news.UnknownInstrumentError as exc:
        raise HTTPException(404, str(exc)) from exc
