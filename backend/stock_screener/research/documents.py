"""Texte des publications de résultats, pour le dossier de l'analyse IA.

On lit les PDF des annonces « Résultats » déposées sur info-financiere.gouv.fr (communiqués
de résultats, rapports semestriels et annuels, information trimestrielle) :
- les `MAX_DOCUMENTS` plus récentes des 6 derniers mois ;
- les `MAX_PAGES` premières pages seulement : un rapport financier fait 50 pages et plus,
  l'essentiel (chiffres clés, faits marquants, perspectives) est au début ;
- texte nettoyé puis coupé à `MAX_CHARS` caractères.

Un document lu ne change plus : il est gardé en cache (`document_text`, par URL). Une
lecture en échec est retentée après `RETRY_AFTER`. Voir docs/ia.md.
"""

import re
from datetime import datetime, timedelta

from sqlmodel import Session, col, select

from stock_screener.db.models import Announcement, DocumentText
from stock_screener.domain.announcements import Category
from stock_screener.providers.news import HttpGet, pdf_text
from stock_screener.referential.normalize import normalize
from stock_screener.research.announcements import INFO_FINANCIERE, WINDOW_DAYS

MAX_DOCUMENTS = 4
MAX_PAGES = 10
MAX_CHARS = 12_000
RETRY_AFTER = timedelta(hours=1)
CUT_MARK = "[…]"

_SPACES = re.compile("[ \t\u00a0]+")


def clean(text: str, limit: int = MAX_CHARS) -> str:
    """Espaces réduits, lignes vides retirées, coupé à `limit` caractères (fin de ligne)."""
    lines = [_SPACES.sub(" ", line).strip() for line in text.splitlines()]
    out = "\n".join(line for line in lines if line)
    if len(out) <= limit:
        return out
    cut = out.rfind("\n", 0, limit)
    return out[: cut if cut > limit // 2 else limit].rstrip() + f"\n{CUT_MARK}"


def results_filings(session: Session, instrument_id: int, now: datetime) -> list[Announcement]:
    """Publications de résultats à lire, de la plus récente à la plus ancienne (un même titre
    déposé deux fois n'est lu qu'une fois)."""
    rows = list(
        session.exec(
            select(Announcement)
            .where(
                Announcement.instrument_id == instrument_id,
                Announcement.source == INFO_FINANCIERE,
                Announcement.category == Category.RESULTS,
                col(Announcement.url).is_not(None),
                col(Announcement.published_at) >= now - timedelta(days=WINDOW_DAYS),
            )
            .order_by(col(Announcement.published_at).desc())
        ).all()
    )
    seen, out = set(), []
    for row in rows:
        key = normalize(row.title)
        if key not in seen:
            seen.add(key)
            out.append(row)
    return out[:MAX_DOCUMENTS]


def cached(session: Session, url: str, now: datetime) -> DocumentText | None:
    """Document en cache, s'il est lu ou si son dernier échec est trop récent pour réessayer."""
    row = session.get(DocumentText, url)
    if row is None:
        return None
    if row.text is not None or now - row.attempted_at < RETRY_AFTER:
        return row
    return None


def read(session: Session, get: HttpGet, url: str, now: datetime) -> DocumentText:
    """Télécharge et lit un document ; l'échec est noté (pas d'exception)."""
    row = session.get(DocumentText, url) or DocumentText(url=url, attempted_at=now)
    row.attempted_at = now
    try:
        text, pages = pdf_text(get(url, None), MAX_PAGES)
    except Exception as exc:
        row.error = f"Document illisible : {exc}"[:300]
    else:
        row.text, row.pages, row.fetched_at, row.error = clean(text), pages, now, None
    session.add(row)
    session.commit()
    return row
