"""Recherche avancée : santé financière (docs/recherche.md) et annonces (docs/annonces.md)."""

import json
from collections.abc import Iterator
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import PlainTextResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlmodel import Session

from stock_screener.api.deps import get_session
from stock_screener.db.models import Instrument
from stock_screener.providers.llm import Message
from stock_screener.research import ai, service
from stock_screener.research import announcements as news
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


# --- Analyse IA (voir docs/ia.md) ------------------------------------------------------


def _ai_deps(request: Request) -> ai.Deps:
    state = request.app.state
    return ai.Deps(state.fundamentals_provider, state.llm_provider, state.document_get)


@router.get("/research/instruments/{instrument_id}/ai")
def ai_state(request: Request, session: SessionDep, instrument_id: int) -> ai.AiState:
    """Modèle prêt ou non, et dernière synthèse (signalée si les données ont changé)."""
    try:
        return ai.state(session, _ai_deps(request), instrument_id, request.app.state.clock())
    except ai.UnknownInstrumentError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.get("/research/instruments/{instrument_id}/ai/dossier", response_class=PlainTextResponse)
def ai_dossier(request: Request, session: SessionDep, instrument_id: int) -> str:
    """Le dossier envoyé au modèle, en Markdown (transparence, mise au point)."""
    try:
        return ai.dossier(session, _ai_deps(request), instrument_id, request.app.state.clock())
    except ai.UnknownInstrumentError as exc:
        raise HTTPException(404, str(exc)) from exc


class MessageIn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=20_000)


class ChatIn(BaseModel):
    messages: list[MessageIn] = Field(max_length=200)


def _ndjson(request: Request, instrument_id: int, run) -> StreamingResponse:
    """Flux d'événements, une ligne JSON par événement. La session est ouverte ici (et non
    par la dépendance) pour rester valable pendant tout le flux."""
    engine = request.app.state.engine
    if engine is None:
        raise HTTPException(503, "Base de données non ouverte")
    with Session(engine) as session:
        if session.get(Instrument, instrument_id) is None:
            raise HTTPException(404, f"Valeur {instrument_id} inconnue")

    def body() -> Iterator[str]:
        with Session(engine) as session:
            for event in run(session):
                yield json.dumps(event, ensure_ascii=False) + "\n"

    return StreamingResponse(body(), media_type="application/x-ndjson")


@router.post("/research/instruments/{instrument_id}/ai/summary")
def ai_summary(request: Request, instrument_id: int) -> StreamingResponse:
    """Génère la synthèse (flux NDJSON) et l'enregistre."""
    deps, now = _ai_deps(request), request.app.state.clock()
    return _ndjson(
        request,
        instrument_id,
        lambda session: ai.summary_stream(session, deps, instrument_id, now),
    )


@router.post("/research/instruments/{instrument_id}/ai/chat")
def ai_chat(request: Request, instrument_id: int, body: ChatIn) -> StreamingResponse:
    """Répond à la dernière question de la conversation (flux NDJSON)."""
    try:
        history = ai.check_conversation([Message(m.role, m.content) for m in body.messages])
    except ai.BadConversationError as exc:
        raise HTTPException(422, str(exc)) from exc
    deps, now = _ai_deps(request), request.app.state.clock()
    return _ndjson(
        request,
        instrument_id,
        lambda session: ai.chat_stream(session, deps, instrument_id, now, history),
    )
