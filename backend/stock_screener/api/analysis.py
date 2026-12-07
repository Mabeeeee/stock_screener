"""Analyse d'une action : barre latérale, valeurs consultées récemment."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlmodel import Session

from stock_screener.analysis import service
from stock_screener.analysis.service import (
    DrawingError,
    Sheet,
    Sidebar,
    UnknownDrawingError,
    UnknownInstrumentError,
)
from stock_screener.api.deps import get_session
from stock_screener.domain.bars import Bar
from stock_screener.domain.enums import DrawingKind
from stock_screener.domain.performance import Period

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


# --- Graphique -------------------------------------------------------------------------


class CandleOut(BaseModel):
    """Format de Lightweight Charts : `time` en secondes UTC (5 et 30 min) ou `YYYY-MM-DD`."""

    time: int | str
    open: float
    high: float
    low: float
    close: float
    volume: int | None


class AveragePointOut(BaseModel):
    time: int | str
    value: float


class AverageOut(BaseModel):
    length: int  # 10, 50, 100, 200 (séances ou semaines, voir `ma_unit`)
    points: list[AveragePointOut]  # sans les premières barres, où la moyenne n'existe pas


class ChartOut(BaseModel):
    instrument_id: int
    period: Period
    interval: str  # "5m" | "30m" | "1d" | "1wk"
    currency: str | None
    bars: list[CandleOut]
    averages: list[AverageOut]
    ma_unit: str | None  # "day" | "week" | None


def _time(bar: Bar, intraday: bool) -> int | str:
    return int(bar.ts.timestamp()) if intraday else bar.ts.date().isoformat()


@router.get("/analysis/instruments/{instrument_id}/chart")
def chart(
    request: Request, session: SessionDep, instrument_id: int, period: Period = Period.HALF
) -> ChartOut:
    """Chandeliers et volume de la période, moyennes mobiles à partir de 3 mois."""
    try:
        result = service.chart(session, instrument_id, period, now=request.app.state.clock())
    except UnknownInstrumentError as exc:
        raise HTTPException(404, str(exc)) from exc
    data = result.data
    intraday = data.interval in ("5m", "30m")
    times = [_time(b, intraday) for b in data.bars]
    return ChartOut(
        instrument_id=instrument_id,
        period=period,
        interval=data.interval,
        currency=result.currency,
        bars=[
            CandleOut(time=t, open=b.open, high=b.high, low=b.low, close=b.close, volume=b.volume)
            for t, b in zip(times, data.bars, strict=True)
        ],
        averages=[
            AverageOut(
                length=ma.length,
                points=[
                    AveragePointOut(time=t, value=v)
                    for t, v in zip(times, ma.values, strict=True)
                    if v is not None
                ],
            )
            for ma in data.averages
        ],
        ma_unit=data.ma_unit,
    )


# --- Tracés ----------------------------------------------------------------------------


class DrawingIn(BaseModel):
    kind: DrawingKind
    p1: float
    t1: int | None = None  # secondes UTC
    t2: int | None = None
    p2: float | None = None


class DrawingOut(BaseModel):
    id: int
    kind: DrawingKind
    t1: int | None
    p1: float
    t2: int | None
    p2: float | None


def _drawing_out(d) -> DrawingOut:
    return DrawingOut(id=d.id, kind=d.kind, t1=d.t1, p1=d.p1, t2=d.t2, p2=d.p2)


@router.get("/analysis/instruments/{instrument_id}/drawings")
def drawings(session: SessionDep, instrument_id: int) -> list[DrawingOut]:
    try:
        return [_drawing_out(d) for d in service.drawings(session, instrument_id)]
    except UnknownInstrumentError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.post("/analysis/instruments/{instrument_id}/drawings", status_code=201)
def add_drawing(session: SessionDep, instrument_id: int, body: DrawingIn) -> DrawingOut:
    try:
        drawing = service.add_drawing(
            session, instrument_id, body.kind, body.p1, t1=body.t1, t2=body.t2, p2=body.p2
        )
    except UnknownInstrumentError as exc:
        raise HTTPException(404, str(exc)) from exc
    except DrawingError as exc:
        raise HTTPException(422, str(exc)) from exc
    return _drawing_out(drawing)


@router.delete("/analysis/instruments/{instrument_id}/drawings", status_code=204)
def clear_drawings(session: SessionDep, instrument_id: int) -> None:
    """Efface tous les tracés de la valeur."""
    try:
        service.clear_drawings(session, instrument_id)
    except UnknownInstrumentError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.delete("/analysis/drawings/{drawing_id}", status_code=204)
def delete_drawing(session: SessionDep, drawing_id: int) -> None:
    try:
        service.delete_drawing(session, drawing_id)
    except UnknownDrawingError as exc:
        raise HTTPException(404, str(exc)) from exc
