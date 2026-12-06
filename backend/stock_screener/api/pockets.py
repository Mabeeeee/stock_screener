"""Poches thématiques : cartes, détail, création, modification, suppression."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlmodel import Session

from stock_screener.api.deps import get_session
from stock_screener.db.models import Pocket
from stock_screener.domain.performance import Period
from stock_screener.pockets import service
from stock_screener.pockets.service import PocketCard, PocketDetail, PocketError

router = APIRouter(tags=["pockets"])
SessionDep = Annotated[Session, Depends(get_session)]


def _refresh_prices(request: Request) -> None:
    """Une valeur suivie ajoutée à une poche a ses cours dans la minute."""
    refresher = getattr(request.app.state, "refresher", None)
    if refresher is not None:
        refresher.trigger()


class PocketIn(BaseModel):
    name: str = Field(max_length=200)
    instrument_ids: list[int]


class PocketOut(BaseModel):
    id: int
    name: str
    instrument_ids: list[int]


class MemberIn(BaseModel):
    instrument_id: int


def _out(session: Session, pocket: Pocket) -> PocketOut:
    return PocketOut(
        id=pocket.id, name=pocket.name, instrument_ids=service.member_ids(session, pocket.id)
    )


@router.get("/pockets")
def pocket_cards(
    request: Request, session: SessionDep, period: Period = Period.MONTH
) -> list[PocketCard]:
    """Une carte par poche : valeur, variation sur la période, mini-courbe."""
    return service.cards(session, period, now=request.app.state.clock())


class PocketName(BaseModel):
    id: int
    name: str


@router.get("/pocket-names")
def pocket_names(session: SessionDep) -> list[PocketName]:
    """Liste légère, sans calcul (saisie manuelle)."""
    return [PocketName(id=p.id, name=p.name) for p in service.list_pockets(session)]


@router.post("/pockets", status_code=201)
def create_pocket(request: Request, session: SessionDep, body: PocketIn) -> PocketOut:
    try:
        pocket = service.create_pocket(session, body.name, body.instrument_ids)
    except PocketError as exc:
        raise HTTPException(422, str(exc)) from exc
    _refresh_prices(request)
    return _out(session, pocket)


@router.get("/pockets/{pocket_id}")
def pocket_detail(request: Request, session: SessionDep, pocket_id: int) -> PocketDetail:
    try:
        return service.detail(session, pocket_id, now=request.app.state.clock())
    except PocketError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.put("/pockets/{pocket_id}")
def update_pocket(
    request: Request, session: SessionDep, pocket_id: int, body: PocketIn
) -> PocketOut:
    """Nouveau nom et nouvelle composition (remplace l'ancienne)."""
    try:
        service.get_pocket(session, pocket_id)
    except PocketError as exc:
        raise HTTPException(404, str(exc)) from exc
    try:
        pocket = service.update_pocket(session, pocket_id, body.name, body.instrument_ids)
    except PocketError as exc:
        raise HTTPException(422, str(exc)) from exc
    _refresh_prices(request)
    return _out(session, pocket)


@router.post("/pockets/{pocket_id}/members", status_code=204)
def add_member(request: Request, session: SessionDep, pocket_id: int, body: MemberIn) -> None:
    """Ajoute une valeur (sans effet si elle y est déjà) : saisie manuelle."""
    try:
        service.get_pocket(session, pocket_id)
    except PocketError as exc:
        raise HTTPException(404, str(exc)) from exc
    try:
        service.add_member(session, pocket_id, body.instrument_id)
    except PocketError as exc:
        raise HTTPException(422, str(exc)) from exc
    _refresh_prices(request)


@router.delete("/pockets/{pocket_id}", status_code=204)
def delete_pocket(session: SessionDep, pocket_id: int) -> None:
    """Supprime la poche ; les transactions ne sont pas touchées."""
    try:
        service.delete_pocket(session, pocket_id)
    except PocketError as exc:
        raise HTTPException(404, str(exc)) from exc
