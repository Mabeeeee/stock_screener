"""Import des avis PDF Fortuneo : aperçu, puis validation.

Les PDF arrivent en base64 dans du JSON (pas de dépendance multipart) et sont lus en
mémoire, jamais enregistrés. L'aperçu est gardé en mémoire jusqu'à sa validation.
"""

import base64
import binascii
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlmodel import Session

from stock_screener.api.deps import get_session
from stock_screener.importers import service
from stock_screener.importers.service import Decision

router = APIRouter(tags=["imports"])
SessionDep = Annotated[Session, Depends(get_session)]

MAX_FILES = 500
MAX_FILE_BYTES = 5 * 1024 * 1024


class UploadedFile(BaseModel):
    name: str = Field(max_length=255)
    content_base64: str


class PreviewIn(BaseModel):
    files: list[UploadedFile] = Field(min_length=1, max_length=MAX_FILES)


def _decode(file: UploadedFile) -> bytes:
    try:
        data = base64.b64decode(file.content_base64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(422, f"{file.name} : contenu illisible") from exc
    if len(data) > MAX_FILE_BYTES:
        raise HTTPException(413, f"{file.name} : fichier trop gros pour un avis")
    return data


@router.post("/imports/preview")
def preview(request: Request, session: SessionDep, body: PreviewIn) -> service.Preview:
    """Lit les avis et dit ce que l'import ferait, ligne par ligne. Rien n'est écrit."""
    files = [(f.name, _decode(f)) for f in body.files]
    result = service.preview(session, files, request.app.state.online_search)
    request.app.state.imports.put(result)
    return result


class CommitIn(BaseModel):
    decisions: dict[str, Decision] = Field(default_factory=dict)


@router.post("/imports/{preview_id}/commit")
def commit(
    request: Request, session: SessionDep, preview_id: str, body: CommitIn
) -> service.CommitResult:
    """Écrit les lignes retenues de l'aperçu (choix de valeurs, lignes forcées ou écartées)."""
    item = request.app.state.imports.pop(preview_id)
    if item is None:
        raise HTTPException(404, "Aperçu expiré : redéposer les avis")
    result = service.commit(session, item, body.decisions, request.app.state.online_search)
    refresher = getattr(request.app.state, "refresher", None)
    if refresher is not None and (result.trades or result.ttfs):
        refresher.trigger()
    return result
