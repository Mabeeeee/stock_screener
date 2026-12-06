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


@router.get("/status")
def get_status(request: Request) -> Status:
    engine = request.app.state.engine
    as_of = None
    if engine is not None:
        with Session(engine) as session:
            as_of = quotes_as_of(session)
    return Status(
        version=__version__, quotes_as_of=as_of, data_source=request.app.state.price_provider.name
    )
