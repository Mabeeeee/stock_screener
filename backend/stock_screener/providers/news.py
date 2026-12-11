"""Sources des annonces (Recherche avancée) : interfaces et formats communs.

Trois familles de sources, chacune derrière une interface simple à remplacer et à simuler :

- `FilingsSource` : informations réglementées déposées par la société (communiqués,
  rapports financiers, droits de vote…), par ISIN. Implémentation : info-financiere.gouv.fr.
- `PressSource` : articles de presse, par nom recherché. Implémentations : Google
  Actualités (RSS), Yahoo (par ticker).
- `InsiderSource` : déclarations des dirigeants (achats, ventes de titres). Implémentation :
  base BDIF de l'AMF.

Le classement (catégories, doublons, filtre des médias) est dans `domain/announcements.py`.
Voir docs/annonces.md.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

USER_AGENT = "StockScreener/0.1 (usage personnel)"
TIMEOUT_S = 15.0

# Requête HTTP GET injectable (tests) : url, paramètres -> corps de la réponse
HttpGet = Callable[[str, dict[str, str] | None], bytes]


def http_get(url: str, params: dict[str, str] | None = None) -> bytes:
    import httpx  # import tardif : inutile hors ligne

    response = httpx.get(
        url,
        params=params,
        headers={"User-Agent": USER_AGENT},
        timeout=TIMEOUT_S,
        follow_redirects=True,
    )
    response.raise_for_status()
    return response.content


def pdf_text(data: bytes, max_pages: int | None = None) -> tuple[str, int]:
    """Texte d'un PDF (pages lues, dans la limite de `max_pages`). Lève une exception si le
    document est illisible."""
    import io

    import pdfplumber

    with pdfplumber.open(io.BytesIO(data)) as pdf:
        pages = pdf.pages if max_pages is None else pdf.pages[:max_pages]
        return "\n".join(page.extract_text() or "" for page in pages), len(pages)


class NewsError(RuntimeError):
    """La source n'a pas répondu (réseau, limitation, format inattendu)."""


@dataclass(frozen=True)
class Filing:
    """Une information réglementée déposée par la société."""

    external_id: str  # identifiant chez la source (unique)
    published_at: datetime  # UTC
    type_label: str  # « Informations réglementées continues »…
    subtype_label: str  # « Informations privilégiées », « Décision de franchissement de seuil »…
    title: str
    language: str | None  # "fr", "en" ou None
    url: str | None  # document (PDF)


@dataclass(frozen=True)
class Article:
    """Un article de presse."""

    external_id: str
    published_at: datetime  # UTC
    title: str  # sans le nom du média
    publisher: str | None
    url: str | None


@dataclass(frozen=True)
class Issuer:
    """Société telle que la connaît la source des déclarations (identifiant interne)."""

    id: str
    name: str


@dataclass(frozen=True)
class DeclarationRef:
    """Une déclaration de dirigeant, avant lecture de son document."""

    external_id: str
    published_at: datetime  # UTC
    url: str  # document PDF


class FilingsSource(Protocol):
    name: str

    def filings(self, isin: str, since: datetime) -> list[Filing]: ...


class PressSource(Protocol):
    name: str

    def articles(self, query: str, ticker: str | None, since: datetime) -> list[Article]:
        """Articles depuis `since`. `query` : nom recherché ; `ticker` : pour Yahoo."""
        ...


class InsiderSource(Protocol):
    name: str

    def find_issuer(self, name: str) -> Issuer | None: ...

    def declarations(self, issuer_id: str, since: datetime) -> list[DeclarationRef]: ...

    def document_text(self, url: str) -> str:
        """Texte du document d'une déclaration (PDF)."""
        ...
