"""Dépendances partagées des routes : session de base, sources externes."""

from collections.abc import Iterator

from fastapi import HTTPException, Request
from sqlmodel import Session


def get_session(request: Request) -> Iterator[Session]:
    engine = getattr(request.app.state, "engine", None)
    if engine is None:
        raise HTTPException(503, "Base de données non ouverte")
    with Session(engine) as session:
        yield session
