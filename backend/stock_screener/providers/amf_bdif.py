"""`InsiderSource` sur la base BDIF de l'AMF : déclarations des dirigeants.

L'AMF publie chaque opération d'un dirigeant (ou d'une personne qui lui est liée) sur les
titres de sa société : achat, vente, souscription… La base BDIF
(bdif.amf-france.org) a une API JSON, gratuite et sans clé, **non documentée** : c'est celle
qu'utilise le site. Elle peut changer sans prévenir.

- Pas de recherche par ISIN : la société est retrouvée par son nom (`find_issuer`), puis
  son identifiant AMF (« jeton », ex. RS00003402) est gardé en base.
- Le détail (qui, achat ou vente, prix, volume) n'est que dans le PDF de la déclaration :
  `document_text` le lit, `domain/announcements.parse_declaration` l'analyse.

Voir docs/annonces.md.
"""

import io
import json
from collections import Counter
from datetime import UTC, datetime

from stock_screener.providers.news import (
    DeclarationRef,
    HttpGet,
    Issuer,
    NewsError,
    http_get,
)
from stock_screener.referential.normalize import normalize

BASE = "https://bdif.amf-france.org/back/api/v1"
INSIDER_TYPE = "DD"  # « Déclarations des dirigeants »


def _when(text: str) -> datetime:
    value = datetime.fromisoformat(text)
    return value.astimezone(UTC) if value.tzinfo else value.replace(tzinfo=UTC)


def pick_issuer(results: list[dict], name: str) -> Issuer | None:
    """Société concernée la plus fréquente dont le nom correspond à `name`."""
    wanted = normalize(name)
    if not wanted:
        return None
    seen: Counter[tuple[str, str]] = Counter()
    for r in results:
        for s in r.get("societes") or []:
            if s.get("role") != "SocieteConcernee" or not s.get("jeton"):
                continue
            company = normalize(s.get("raisonSociale") or "")
            if company and (company.startswith(wanted) or wanted.startswith(company)):
                seen[(s["jeton"], s["raisonSociale"])] += 1
    if not seen:
        return None
    (jeton, label), _ = seen.most_common(1)[0]
    return Issuer(jeton, label)


def parse_declarations(results: list[dict], since: datetime) -> list[DeclarationRef]:
    out = []
    for r in results:
        when = r.get("datePublication") or r.get("dateInformation")
        docs = [d for d in r.get("documents") or [] if d.get("path") and d.get("accessible")]
        if not when or not docs or not r.get("numero"):
            continue
        published = _when(when)
        if published < since:
            continue
        out.append(DeclarationRef(r["numero"], published, f"{BASE}/documents/{docs[0]['path']}"))
    return out


class AmfBdif:
    name = "AMF (BDIF)"

    def __init__(self, get: HttpGet = http_get):
        self._get = get

    def _search(self, params: dict[str, str]) -> list[dict]:
        try:
            body = json.loads(self._get(f"{BASE}/informations", params))
        except Exception as exc:
            raise NewsError(f"AMF (BDIF) injoignable : {exc}") from exc
        return body.get("result") or []

    def find_issuer(self, name: str) -> Issuer | None:
        results = self._search(
            {"rechercheTexte": name, "typesInformation": INSIDER_TYPE, "size": "50"}
        )
        return pick_issuer(results, name)

    def declarations(self, issuer_id: str, since: datetime) -> list[DeclarationRef]:
        results = self._search(
            {"jetons": issuer_id, "typesInformation": INSIDER_TYPE, "size": "100"}
        )
        return parse_declarations(results, since)

    def document_text(self, url: str) -> str:
        import pdfplumber

        try:
            data = self._get(url, None)
        except Exception as exc:
            raise NewsError(f"Déclaration AMF illisible : {exc}") from exc
        try:
            with pdfplumber.open(io.BytesIO(data)) as pdf:
                return "\n".join(page.extract_text() or "" for page in pdf.pages)
        except Exception as exc:
            raise NewsError(f"Déclaration AMF illisible : {exc}") from exc
