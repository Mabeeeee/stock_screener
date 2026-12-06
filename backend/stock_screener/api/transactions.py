"""Comptes et journal de transactions : lecture, saisie manuelle, suppression."""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlmodel import Session

from stock_screener.api.deps import get_session
from stock_screener.db.models import Account, Instrument, Trade
from stock_screener.domain.enums import AccountKind, Source, TradeKind
from stock_screener.transactions import service
from stock_screener.transactions.service import TransactionError

router = APIRouter(tags=["transactions"])
SessionDep = Annotated[Session, Depends(get_session)]


def _refresh_prices(request: Request) -> None:
    """Une nouvelle valeur a ses cours dans la minute (voir prices/refresher.py)."""
    refresher = getattr(request.app.state, "refresher", None)
    if refresher is not None:
        refresher.trigger()


# --- Comptes ---------------------------------------------------------------------------


class AccountOut(BaseModel):
    id: int
    number: str
    kind: AccountKind
    label: str


class AccountIn(BaseModel):
    number: str = Field(min_length=1, max_length=40)
    kind: AccountKind
    label: str = ""


def _account_out(account: Account) -> AccountOut:
    return AccountOut(id=account.id, number=account.number, kind=account.kind, label=account.label)


@router.get("/accounts")
def accounts(session: SessionDep) -> list[AccountOut]:
    return [_account_out(a) for a in service.list_accounts(session)]


@router.post("/accounts", status_code=201)
def create_account(session: SessionDep, body: AccountIn) -> AccountOut:
    try:
        return _account_out(service.create_account(session, body.number, body.kind, body.label))
    except TransactionError as exc:
        raise HTTPException(422, str(exc)) from exc


# --- Transactions ----------------------------------------------------------------------


class TradeOut(BaseModel):
    id: int
    account_id: int
    instrument_id: int
    instrument_name: str
    kind: TradeKind
    executed_at: datetime
    time_known: bool
    date_known: bool
    quantity: Decimal
    price: Decimal
    currency: str
    fx_rate: Decimal | None
    gross_eur: Decimal
    fees_eur: Decimal
    net_eur: Decimal
    source: Source
    source_ref: str | None
    note: str | None


class WrittenOut(BaseModel):
    trade: TradeOut
    warnings: list[str]


def _trade_out(session: Session, trade: Trade) -> TradeOut:
    instrument = session.get(Instrument, trade.instrument_id)
    return TradeOut(
        **trade.model_dump(exclude={"listing_id", "created_at"}),
        instrument_name=instrument.name if instrument else "?",
    )


@router.get("/transactions")
def transactions(
    session: SessionDep, instrument_id: int | None = None, account_id: int | None = None
) -> list[TradeOut]:
    """Journal, du plus récent au plus ancien."""
    return [_trade_out(session, t) for t in service.list_trades(session, instrument_id, account_id)]


class OpeningIn(BaseModel):
    account_id: int
    instrument_id: int
    quantity: Decimal = Field(gt=0)
    pru_eur: Decimal = Field(gt=0, description="PRU frais inclus, en euros")
    opened_on: date | None = Field(
        None, description="Facultative : sans elle, la position entre au cours du jour"
    )
    note: str | None = None


@router.post("/transactions/opening", status_code=201)
def create_opening(request: Request, session: SessionDep, body: OpeningIn) -> WrittenOut:
    """« Importer manuellement une valeur » : position d'ouverture (quantité x PRU)."""
    try:
        written = service.create_opening(
            session,
            body.account_id,
            body.instrument_id,
            body.quantity,
            body.pru_eur,
            body.opened_on,
            body.note,
            now=request.app.state.clock(),
        )
    except TransactionError as exc:
        raise HTTPException(422, str(exc)) from exc
    _refresh_prices(request)
    return WrittenOut(trade=_trade_out(session, written.trade), warnings=written.warnings)


class TradeIn(BaseModel):
    account_id: int
    instrument_id: int
    kind: TradeKind
    executed_at: datetime = Field(description="Avec fuseau : 2026-11-20T16:49:47+01:00")
    quantity: Decimal = Field(gt=0)
    price: Decimal = Field(gt=0, description="En devise de cotation")
    fees_eur: Decimal = Field(Decimal(0), ge=0)
    fx_rate: Decimal | None = Field(None, gt=0, description="Unités de devise pour 1 €")
    net_eur: Decimal | None = Field(None, description="Montant net de l'avis (fait foi)")
    note: str | None = None


@router.post("/transactions", status_code=201)
def create_trade(request: Request, session: SessionDep, body: TradeIn) -> WrittenOut:
    """Achat ou vente saisi à la main."""
    try:
        written = service.create_trade(
            session,
            body.account_id,
            body.instrument_id,
            body.kind,
            body.executed_at,
            body.quantity,
            body.price,
            body.fees_eur,
            body.fx_rate,
            body.net_eur,
            body.note,
        )
    except TransactionError as exc:
        raise HTTPException(422, str(exc)) from exc
    _refresh_prices(request)
    return WrittenOut(trade=_trade_out(session, written.trade), warnings=written.warnings)


class NoteIn(BaseModel):
    note: str | None


@router.patch("/transactions/{trade_id}")
def update_note(session: SessionDep, trade_id: int, body: NoteIn) -> TradeOut:
    """Seule la note se modifie ; pour le reste, supprimer puis ressaisir (ou réimporter)."""
    try:
        return _trade_out(session, service.update_note(session, trade_id, body.note))
    except TransactionError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.delete("/transactions/{trade_id}", status_code=204)
def delete_trade(session: SessionDep, trade_id: int) -> None:
    try:
        service.delete_trade(session, trade_id)
    except TransactionError as exc:
        raise HTTPException(404, str(exc)) from exc
