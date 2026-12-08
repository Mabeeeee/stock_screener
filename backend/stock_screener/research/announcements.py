"""Annonces d'une valeur : lecture des sources, cache en base, réponse de l'API.

- 4 sources, chacune avec sa dernière lecture (`announcement_fetch`) : relue à l'ouverture
  de l'écran si elle a plus d'une heure (`MAX_AGE`), ou à la demande (« Actualiser »).
- Hors ligne : le cache est gardé, l'erreur notée, nouvelle tentative après `RETRY_AFTER`.
- Fenêtre : les 6 derniers mois (`WINDOW_DAYS`).
- Déclarations des dirigeants : la liste vient de l'AMF, le détail de chaque PDF. Les PDF
  sont lus par lots (`DOCUMENTS_PER_REFRESH`) : les autres restent « en attente ».

Voir docs/annonces.md.
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import delete
from sqlmodel import Session, col, select

from stock_screener.db.models import (
    Announcement,
    AnnouncementFetch,
    AnnouncementSettings,
    InsiderTradeRow,
    Instrument,
    Listing,
)
from stock_screener.db.types import utc_now
from stock_screener.domain import announcements as d
from stock_screener.domain.announcements import Category
from stock_screener.providers.news import FilingsSource, InsiderSource, NewsError, PressSource

WINDOW_DAYS = 183
MAX_AGE = timedelta(hours=1)
RETRY_AFTER = timedelta(minutes=15)
ISSUER_RECHECK = timedelta(days=30)  # société introuvable à l'AMF : nouvel essai après
DOCUMENTS_PER_REFRESH = 12
KEEP_DAYS = 400  # au-delà, les annonces sont supprimées du cache

INFO_FINANCIERE = "INFO_FINANCIERE"
GOOGLE_NEWS = "GOOGLE_NEWS"
YAHOO = "YAHOO"
AMF = "AMF"
SOURCE_LABELS = {
    INFO_FINANCIERE: "info-financiere.gouv.fr",
    GOOGLE_NEWS: "Google Actualités",
    YAHOO: "Yahoo",
    AMF: "AMF (déclarations des dirigeants)",
}
INSIDER_TITLE = "Déclaration de dirigeant"


class UnknownInstrumentError(LookupError):
    pass


@dataclass
class NewsSources:
    """Sources injectées dans l'application (remplaçables, simulées en test)."""

    filings: FilingsSource
    google: PressSource
    yahoo: PressSource
    insider: InsiderSource


def default_sources() -> NewsSources:
    from stock_screener.providers.amf_bdif import AmfBdif
    from stock_screener.providers.info_financiere import InfoFinanciere
    from stock_screener.providers.press import GoogleNews, YahooNews

    return NewsSources(InfoFinanciere(), GoogleNews(), YahooNews(), AmfBdif())


# --- Réponse ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AnnouncementOut:
    id: int
    category: Category
    published_at: datetime
    title: str
    subtype: str | None
    publisher: str | None
    url: str | None
    alt_url: str | None  # version anglaise
    language: str | None
    source: str
    pending: bool  # déclaration de dirigeant pas encore lue
    insider: d.InsiderSummary | None


@dataclass(frozen=True)
class SourceStatus:
    key: str
    label: str
    active: bool  # interrogée pour cette valeur
    fetched_at: datetime | None
    error: str | None
    note: str | None  # pourquoi elle n'est pas interrogée, ou ce qu'il faut savoir


@dataclass(frozen=True)
class Announcements:
    instrument_id: int
    name: str
    window_days: int
    counts: dict[str, int]  # "ALL" et chaque catégorie
    items: list[AnnouncementOut]
    sources: list[SourceStatus]
    press_name: str  # nom recherché dans la presse
    press_name_default: str  # nom déduit de celui de la valeur
    amf_issuer: str | None  # société retrouvée à l'AMF


# --- Lecture des sources ---------------------------------------------------------------


@dataclass
class _Context:
    instrument: Instrument
    isin: str | None
    ticker: str | None
    settings: AnnouncementSettings
    press_name: str
    notes: dict[str, str] = field(default_factory=dict)


def _context(session: Session, instrument_id: int) -> _Context:
    instrument = session.get(Instrument, instrument_id)
    if instrument is None:
        raise UnknownInstrumentError(f"Valeur {instrument_id} inconnue")
    listing = session.exec(
        select(Listing).where(
            Listing.instrument_id == instrument_id, col(Listing.is_pricing).is_(True)
        )
    ).first()
    settings = session.get(AnnouncementSettings, instrument_id) or AnnouncementSettings(
        instrument_id=instrument_id
    )
    name = settings.press_name or d.press_name(instrument.name)
    return _Context(
        instrument, instrument.isin, listing.ticker if listing else None, settings, name
    )


def _needs_fetch(row: AnnouncementFetch | None, now: datetime) -> bool:
    if row is None:
        return True
    if row.fetched_at is not None and now - row.fetched_at < MAX_AGE:
        return False
    return now - row.attempted_at >= RETRY_AFTER


def _replace(session: Session, instrument_id: int, source: str, rows: list[Announcement]) -> None:
    session.exec(
        delete(Announcement).where(
            col(Announcement.instrument_id) == instrument_id, col(Announcement.source) == source
        )
    )
    session.add_all(rows)


def _fetch_filings(session: Session, sources: NewsSources, ctx: _Context, since: datetime):
    merged = d.merge_languages(sources.filings.filings(ctx.isin, since))
    rows = [
        Announcement(
            instrument_id=ctx.instrument.id,
            source=INFO_FINANCIERE,
            external_id=m.filing.external_id,
            published_at=m.filing.published_at,
            category=m.category,
            subtype=m.filing.subtype_label or None,
            title=m.filing.title,
            publisher=None,
            url=m.filing.url,
            alt_url=m.alt_url,
            language=m.filing.language,
        )
        for m in merged
    ]
    _replace(session, ctx.instrument.id, INFO_FINANCIERE, rows)


def _fetch_press(
    session: Session, source: PressSource, key: str, ctx: _Context, since: datetime
) -> None:
    articles = d.filter_press(source.articles(ctx.press_name, ctx.ticker, since), ctx.press_name)
    rows = [
        Announcement(
            instrument_id=ctx.instrument.id,
            source=key,
            external_id=a.external_id,
            published_at=a.published_at,
            category=Category.PRESS,
            title=a.title,
            publisher=a.publisher,
            url=a.url,
        )
        for a in articles
    ]
    _replace(session, ctx.instrument.id, key, rows)


def _fetch_insiders(
    session: Session, sources: NewsSources, ctx: _Context, since: datetime, now: datetime
) -> None:
    s = ctx.settings
    if s.amf_issuer_id is None and (
        s.amf_checked_at is None or now - s.amf_checked_at >= ISSUER_RECHECK
    ):
        issuer = sources.insider.find_issuer(d.press_name(ctx.instrument.name))
        s.amf_checked_at = now
        if issuer is not None:
            s.amf_issuer_id, s.amf_issuer_name = issuer.id, issuer.name
        session.add(s)
    if s.amf_issuer_id is None:
        return
    known = set(
        session.exec(
            select(Announcement.external_id).where(
                Announcement.instrument_id == ctx.instrument.id, Announcement.source == AMF
            )
        ).all()
    )
    for ref in sources.insider.declarations(s.amf_issuer_id, since):
        if ref.external_id in known:
            continue
        session.add(
            Announcement(
                instrument_id=ctx.instrument.id,
                source=AMF,
                external_id=ref.external_id,
                published_at=ref.published_at,
                category=Category.INSIDER,
                title=INSIDER_TITLE,
                publisher="AMF",
                url=ref.url,
                language="fr",
                pending=True,
            )
        )
    session.flush()
    pending = session.exec(
        select(Announcement)
        .where(
            Announcement.instrument_id == ctx.instrument.id,
            Announcement.source == AMF,
            col(Announcement.pending).is_(True),
        )
        .order_by(col(Announcement.published_at).desc())
        .limit(DOCUMENTS_PER_REFRESH)
    ).all()
    for row in pending:
        try:
            declaration = d.parse_declaration(sources.insider.document_text(row.url or ""))
        except NewsError:
            continue  # gardée en attente, relue à la prochaine actualisation
        for seq, t in enumerate(declaration.trades):
            session.add(
                InsiderTradeRow(
                    announcement_id=row.id,
                    seq=seq,
                    person=declaration.person,
                    nature=t.nature,
                    trade_date=t.trade_date,
                    price=t.price,
                    volume=t.volume,
                    currency=t.currency,
                    instrument=t.instrument,
                    plan=t.plan,
                )
            )
        row.pending = False
        session.add(row)


def refresh(
    session: Session,
    sources: NewsSources,
    instrument_id: int,
    now: datetime | None = None,
    force: bool = False,
    only: set[str] | None = None,
) -> None:
    """Relit les sources dont le cache est trop vieux (toutes si `force`)."""
    now = now or utc_now()
    ctx = _context(session, instrument_id)
    since = now - timedelta(days=WINDOW_DAYS)
    jobs = {
        INFO_FINANCIERE: (lambda: _fetch_filings(session, sources, ctx, since))
        if ctx.isin
        else None,
        GOOGLE_NEWS: lambda: _fetch_press(session, sources.google, GOOGLE_NEWS, ctx, since),
        YAHOO: (lambda: _fetch_press(session, sources.yahoo, YAHOO, ctx, since))
        if ctx.ticker
        else None,
        AMF: lambda: _fetch_insiders(session, sources, ctx, since, now),
    }
    for key, job in jobs.items():
        if job is None or (only is not None and key not in only):
            continue
        row = session.get(AnnouncementFetch, (instrument_id, key))
        if not force and not _needs_fetch(row, now):
            continue
        row = row or AnnouncementFetch(instrument_id=instrument_id, source=key, attempted_at=now)
        row.attempted_at = now
        try:
            job()
            row.fetched_at, row.error = now, None
        except NewsError as exc:
            session.rollback()
            row = session.get(AnnouncementFetch, (instrument_id, key)) or AnnouncementFetch(
                instrument_id=instrument_id, source=key, attempted_at=now
            )
            row.attempted_at, row.error = now, str(exc)
        session.add(row)
        session.commit()
    session.exec(
        delete(Announcement).where(
            col(Announcement.instrument_id) == instrument_id,
            col(Announcement.published_at) < now - timedelta(days=KEEP_DAYS),
        )
    )
    session.commit()


# --- Réponse ---------------------------------------------------------------------------


def _insider(session: Session, row: Announcement) -> d.InsiderSummary | None:
    if row.category is not Category.INSIDER or row.pending:
        return None
    trades = session.exec(
        select(InsiderTradeRow)
        .where(InsiderTradeRow.announcement_id == row.id)
        .order_by(col(InsiderTradeRow.seq))
    ).all()
    if not trades:
        return None
    return d.summarize(
        trades[0].person,
        [
            d.InsiderTrade(
                t.nature, t.trade_date, t.price, t.volume, t.currency, t.instrument, t.plan
            )
            for t in trades
        ],
    )


def _sources(session: Session, ctx: _Context) -> list[SourceStatus]:
    out = []
    for key, label in SOURCE_LABELS.items():
        row = session.get(AnnouncementFetch, (ctx.instrument.id, key))
        note = None
        active = True
        if key == INFO_FINANCIERE and not ctx.isin:
            active, note = False, "valeur sans ISIN"
        elif key == YAHOO and not ctx.ticker:
            active, note = False, "valeur sans ticker"
        elif key == AMF and ctx.settings.amf_issuer_id is None and ctx.settings.amf_checked_at:
            note = "société introuvable dans la base de l'AMF"
        out.append(
            SourceStatus(
                key,
                label,
                active,
                row.fetched_at if row else None,
                row.error if row else None,
                note,
            )
        )
    return out


def announcements(
    session: Session,
    sources: NewsSources,
    instrument_id: int,
    now: datetime | None = None,
    force: bool = False,
) -> Announcements:
    """Annonces des 6 derniers mois, en relisant les sources dont le cache est trop vieux."""
    now = now or utc_now()
    refresh(session, sources, instrument_id, now, force)
    return read(session, instrument_id, now)


def read(session: Session, instrument_id: int, now: datetime | None = None) -> Announcements:
    now = now or utc_now()
    ctx = _context(session, instrument_id)
    rows = session.exec(
        select(Announcement)
        .where(
            Announcement.instrument_id == instrument_id,
            col(Announcement.published_at) >= now - timedelta(days=WINDOW_DAYS),
        )
        .order_by(col(Announcement.published_at).desc(), col(Announcement.id))
    ).all()
    items = [
        AnnouncementOut(
            id=r.id,
            category=r.category,
            published_at=r.published_at,
            title=r.title,
            subtype=r.subtype,
            publisher=r.publisher,
            url=r.url,
            alt_url=r.alt_url,
            language=r.language,
            source=r.source,
            pending=r.pending,
            insider=_insider(session, r),
        )
        for r in rows
    ]
    counts = {"ALL": len(items)} | {c.value: 0 for c in Category}
    for item in items:
        counts[item.category.value] += 1
    return Announcements(
        instrument_id=instrument_id,
        name=ctx.instrument.name,
        window_days=WINDOW_DAYS,
        counts=counts,
        items=items,
        sources=_sources(session, ctx),
        press_name=ctx.press_name,
        press_name_default=d.press_name(ctx.instrument.name),
        amf_issuer=ctx.settings.amf_issuer_name,
    )


def set_press_name(
    session: Session,
    sources: NewsSources,
    instrument_id: int,
    name: str | None,
    now: datetime | None = None,
) -> Announcements:
    """Change le nom recherché dans la presse (None ou vide : nom par défaut) et relit la presse."""
    now = now or utc_now()
    ctx = _context(session, instrument_id)
    cleaned = " ".join((name or "").split())
    ctx.settings.press_name = (
        None if not cleaned or cleaned == d.press_name(ctx.instrument.name) else cleaned
    )
    session.add(ctx.settings)
    session.commit()
    refresh(session, sources, instrument_id, now, force=True, only={GOOGLE_NEWS, YAHOO})
    return read(session, instrument_id, now)
