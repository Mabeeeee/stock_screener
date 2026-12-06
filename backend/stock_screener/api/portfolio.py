"""Portefeuille valorisé : positions, performance d'une période, mini-courbes."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel
from sqlmodel import Session

from stock_screener.api.deps import get_session
from stock_screener.domain.performance import Period
from stock_screener.portfolio import service
from stock_screener.portfolio.service import PortfolioSummary, PositionLine, SparkRange

router = APIRouter(tags=["portfolio"])
SessionDep = Annotated[Session, Depends(get_session)]


class PortfolioOut(BaseModel):
    summary: PortfolioSummary
    positions: list[PositionLine]


@router.get("/portfolio")
def get_portfolio(request: Request, session: SessionDep) -> PortfolioOut:
    """Positions ouvertes (tous comptes) au dernier cours, triées par valeur, et totaux."""
    view = service.portfolio(session, now=request.app.state.clock())
    return PortfolioOut(summary=view.summary, positions=view.positions)


class PerfPointOut(BaseModel):
    """`time` au format de Lightweight Charts : secondes UTC (Jour, Semaine) ou YYYY-MM-DD."""

    time: int | str
    value_eur: float
    gain_eur: float  # gain cumulé depuis le début de la période, achats et ventes neutralisés
    return_pct: float  # performance cumulée (ratio), pondérée par le temps


class PerformanceOut(BaseModel):
    period: Period
    start_value_eur: float
    end_value_eur: float
    gain_eur: float
    return_pct: float
    points: list[PerfPointOut]


def _parse_ids(raw: str | None) -> set[int] | None:
    if raw is None:
        return None
    try:
        return {int(part) for part in raw.split(",") if part.strip()}
    except ValueError as exc:
        raise HTTPException(422, f"Identifiants invalides : {raw!r}") from exc


@router.get("/portfolio/performance")
def get_performance(
    request: Request,
    session: SessionDep,
    period: Period = Period.MONTH,
    instrument_ids: Annotated[
        str | None, Query(description="Limiter à ces valeurs (poche, ligne) : 1,2,3")
    ] = None,
) -> PerformanceOut:
    perf = service.performance(
        session, period, _parse_ids(instrument_ids), now=request.app.state.clock()
    )
    return PerformanceOut(
        period=period,
        start_value_eur=perf.start_value_eur,
        end_value_eur=perf.end_value_eur,
        gain_eur=perf.gain_eur,
        return_pct=perf.return_pct,
        points=[
            PerfPointOut(
                time=p.label, value_eur=p.value_eur, gain_eur=p.gain_eur, return_pct=p.return_pct
            )
            for p in perf.points
        ],
    )


@router.get("/portfolio/sparklines")
def get_sparklines(
    request: Request,
    session: SessionDep,
    range: SparkRange = SparkRange.DAY,
    instrument_ids: Annotated[
        str | None, Query(description="Ces valeurs, détenues ou non (poche) : 1,2,3")
    ] = None,
) -> dict[int, list[float]]:
    """Cours (devise de cotation) des positions ouvertes, ou de certaines valeurs : dernière
    séance ou un mois."""
    return service.sparklines(
        session, range, now=request.app.state.clock(), instrument_ids=_parse_ids(instrument_ids)
    )
