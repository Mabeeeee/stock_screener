"""État de l'application."""

from datetime import datetime

from fastapi import APIRouter, Request
from pydantic import BaseModel
from sqlmodel import Session

from stock_screener import __version__
from stock_screener.prices.service import quotes_as_of

router = APIRouter(tags=["system"])


class Status(BaseModel):
    version: str
    # Horodatage des derniers cours en cache ; None tant qu'aucun cours n'a été récupéré.
    quotes_as_of: datetime | None
    data_source: str
    # Rafraîchissement des cours (False / None s'il n'est pas démarré).
    prices_refreshing: bool = False  # synchronisation demandée ou en cours
    prices_error: str | None = None  # dernière synchronisation en échec (hors ligne…)


@router.get("/status")
def get_status(request: Request) -> Status:
    engine = request.app.state.engine
    as_of = None
    if engine is not None:
        with Session(engine) as session:
            as_of = quotes_as_of(session)
    refresher = getattr(request.app.state, "refresher", None)
    state = refresher.state() if refresher else None
    return Status(
        version=__version__,
        quotes_as_of=as_of,
        data_source=request.app.state.price_provider.name,
        prices_refreshing=bool(state and (state.pending or state.running)),
        prices_error=state.last_error if state else None,
    )
