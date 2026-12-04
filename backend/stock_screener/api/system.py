"""État de l'application."""

from datetime import datetime

from fastapi import APIRouter
from pydantic import BaseModel

from stock_screener import __version__

router = APIRouter(tags=["system"])


class Status(BaseModel):
    version: str
    # Horodatage des derniers cours chargés ; None tant qu'aucun cours n'a été récupéré.
    quotes_as_of: datetime | None
    data_source: str


@router.get("/status")
def get_status() -> Status:
    return Status(version=__version__, quotes_as_of=None, data_source="yfinance")
