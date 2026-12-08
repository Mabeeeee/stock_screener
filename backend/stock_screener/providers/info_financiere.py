"""`FilingsSource` sur info-financiere.gouv.fr : informations réglementées, par ISIN.

Site officiel de stockage des informations réglementées des sociétés cotées (DILA), avec une
API ouverte (Opendatasoft), sans clé. Jeu de données `flux-amf-new-prod` : un
enregistrement par document déposé (version française et anglaise séparées), avec le type
et le sous-type officiels et le lien du PDF.

Couverture : les sociétés dont la France est l'État membre d'origine (y compris certaines
étrangères comme STMicroelectronics). Pas Stellantis ni Airbus (déposées aux Pays-Bas).
Voir docs/annonces.md.
"""

import json
from datetime import UTC, datetime

from stock_screener.providers.news import Filing, HttpGet, NewsError, http_get

URL = (
    "https://www.info-financiere.gouv.fr/api/explore/v2.1/catalog/datasets/"
    "flux-amf-new-prod/records"
)
PAGE = 100  # maximum de l'API par page
MAX_PAGES = 5

_LANGUAGES = {"français": "fr", "anglais": "en"}


def _when(text: str) -> datetime:
    """Horodatage de dépôt : ISO avec décalage (UTC en pratique)."""
    value = datetime.fromisoformat(text)
    return value.astimezone(UTC) if value.tzinfo else value.replace(tzinfo=UTC)


def parse(records: list[dict]) -> list[Filing]:
    out = []
    for r in records:
        when = r.get("informationdeposee_inf_dat_emt") or r.get("uin_dat_amf")
        ext = r.get("fichierdecontenu_inf_fic_nom") or r.get("uin_idt_uin")
        if not when or not ext:
            continue
        language = (r.get("informationdeposee_inf_lng_inf") or "").strip().lower()
        out.append(
            Filing(
                external_id=str(ext),
                published_at=_when(when),
                type_label=r.get("type_d_information") or "",
                subtype_label=r.get("sous_type_d_information") or "",
                title=(r.get("informationdeposee_inf_tit_inf") or "").strip() or "Sans titre",
                language=_LANGUAGES.get(language),
                url=r.get("url_de_recuperation"),
            )
        )
    return out


class InfoFinanciere:
    name = "info-financiere.gouv.fr"

    def __init__(self, get: HttpGet = http_get):
        self._get = get

    def filings(self, isin: str, since: datetime) -> list[Filing]:
        where = (
            f'identificationsociete_iso_cd_isi="{isin}" '
            f"and informationdeposee_inf_dat_emt >= date'{since.date().isoformat()}'"
        )
        records: list[dict] = []
        try:
            for page in range(MAX_PAGES):
                body = json.loads(
                    self._get(
                        URL,
                        {
                            "where": where,
                            "order_by": "informationdeposee_inf_dat_emt desc",
                            "limit": str(PAGE),
                            "offset": str(page * PAGE),
                        },
                    )
                )
                batch = body.get("results") or []
                records.extend(batch)
                if len(batch) < PAGE:
                    break
        except NewsError:
            raise
        except Exception as exc:
            raise NewsError(f"info-financiere.gouv.fr injoignable : {exc}") from exc
        return parse(records)
