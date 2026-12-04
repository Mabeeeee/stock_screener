"""Référentiel des valeurs : mise à jour depuis Euronext, recherche, ajout depuis Yahoo.

Les valeurs vivent dans les tables `instrument` (la valeur, son ISIN) et `listing` (ses
cotations). Le référentiel Euronext les pré-remplit ; une valeur introuvable localement est
cherchée en ligne puis ajoutée à la demande.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import and_, func, or_
from sqlmodel import Session, select

from stock_screener.db.models import AppMeta, Instrument, Listing
from stock_screener.db.types import UTC_FORMAT, utc_now
from stock_screener.domain.enums import InstrumentKind, ListingSource
from stock_screener.referential.euronext import EuronextRow
from stock_screener.referential.markets import EURONEXT_MARKETS, MIC_COUNTRY, yahoo_exchange
from stock_screener.referential.normalize import country_of_isin, is_isin, normalize
from stock_screener.referential.online import OnlineCandidate, OnlineSearch

META_EURONEXT_REFRESHED_AT = "referential.euronext.refreshed_at"
REFRESH_MAX_AGE = timedelta(days=30)
_MIC_RANK = {m.mic: m.rank for m in EURONEXT_MARKETS.values()}


# --- Résultats ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SearchHit:
    instrument_id: int
    name: str
    isin: str | None
    kind: InstrumentKind
    ticker: str | None  # cotation de référence
    mic: str | None
    market: str | None
    currency: str | None


@dataclass(frozen=True)
class OnlineHit:
    candidate: OnlineCandidate
    isin: str | None  # connu seulement si la recherche portait sur un ISIN
    instrument_id: int | None  # déjà dans le référentiel ?


@dataclass
class RefreshResult:
    instruments_created: int = 0
    instruments_updated: int = 0
    listings_created: int = 0
    listings_updated: int = 0
    conflicts: list[str] = field(default_factory=list)
    refreshed_at: datetime | None = None


@dataclass(frozen=True)
class ReferentialStatus:
    refreshed_at: datetime | None
    instruments: int
    listings: int


# --- Mise à jour depuis Euronext --------------------------------------------------------


def refresh_from_euronext(session: Session, rows: list[EuronextRow]) -> RefreshResult:
    """Ajoute ou met à jour valeurs et cotations ; ne supprime jamais rien.

    - Une valeur ajoutée plus tôt depuis Yahoo (sans ISIN) est reconnue par son ticker et
      reçoit son ISIN.
    - La cotation de référence n'est choisie que si la valeur n'en a pas encore (un choix
      antérieur est respecté) : marché principal du pays de l'ISIN de préférence.
    """
    result = RefreshResult()
    instruments = session.exec(select(Instrument)).all()
    by_isin = {i.isin: i for i in instruments if i.isin}
    by_id = {i.id: i for i in instruments}
    listings = session.exec(select(Listing)).all()
    by_ticker = {lst.ticker: lst for lst in listings if lst.ticker}
    by_key = {(lst.instrument_id, lst.mic): lst for lst in listings}
    has_pricing = {lst.instrument_id for lst in listings if lst.is_pricing}

    groups: dict[str, list[EuronextRow]] = defaultdict(list)
    for row in rows:
        groups[row.isin].append(row)

    for isin, group in groups.items():
        instrument = by_isin.get(isin) or _instrument_without_isin(group, by_ticker, by_id)
        name = group[0].name
        if instrument is None:
            instrument = Instrument(
                isin=isin,
                name=name,
                country=country_of_isin(isin),
                search_name=normalize(name),
            )
            session.add(instrument)
            session.flush()
            by_isin[isin] = by_id[instrument.id] = instrument
            result.instruments_created += 1
        elif (instrument.isin, instrument.name) != (isin, name):
            instrument.isin = isin
            instrument.name = name
            instrument.search_name = normalize(name)
            instrument.country = country_of_isin(isin)
            by_isin[isin] = instrument
            result.instruments_updated += 1

        new_listings = []
        for row in group:
            listing = _upsert_listing(session, instrument, row, by_ticker, by_key, result)
            if listing is not None:
                new_listings.append((row, listing))

        if instrument.id not in has_pricing and new_listings:
            _, best = min(new_listings, key=lambda rl: _pricing_rank(rl[0], isin))
            best.is_pricing = True
            has_pricing.add(instrument.id)

    result.refreshed_at = utc_now()
    _set_meta(session, META_EURONEXT_REFRESHED_AT, result.refreshed_at.strftime(UTC_FORMAT))
    session.commit()
    return result


def _instrument_without_isin(group, by_ticker, by_id) -> Instrument | None:
    for row in group:
        listing = by_ticker.get(row.ticker)
        if listing is not None and by_id[listing.instrument_id].isin is None:
            return by_id[listing.instrument_id]
    return None


def _upsert_listing(session, instrument, row, by_ticker, by_key, result) -> Listing | None:
    owner = by_ticker.get(row.ticker)
    if owner is not None and owner.instrument_id != instrument.id:
        result.conflicts.append(
            f"{row.ticker} ({row.name}) : ticker déjà attribué à une autre valeur, ignoré"
        )
        return None
    listing = by_key.get((instrument.id, row.venue.mic)) or owner
    if listing is None:
        listing = Listing(instrument_id=instrument.id, mic=row.venue.mic, currency=row.currency)
        session.add(listing)
        result.listings_created += 1
    elif (listing.ticker, listing.currency, listing.market, listing.mic) != (
        row.ticker,
        row.currency,
        row.market,
        row.venue.mic,
    ):
        result.listings_updated += 1
    listing.mic = row.venue.mic
    listing.ticker = row.ticker
    listing.currency = row.currency
    listing.market = row.market
    listing.source = ListingSource.EURONEXT
    by_ticker[row.ticker] = by_key[(instrument.id, row.venue.mic)] = listing
    return listing


def _pricing_rank(row: EuronextRow, isin: str) -> tuple[int, int]:
    home = MIC_COUNTRY.get(row.venue.mic) == country_of_isin(isin)
    return (0 if home else 1, row.venue.rank)


def referential_status(session: Session) -> ReferentialStatus:
    meta = session.get(AppMeta, META_EURONEXT_REFRESHED_AT)
    refreshed_at = (
        datetime.strptime(meta.value, UTC_FORMAT).replace(tzinfo=utc_now().tzinfo) if meta else None
    )
    return ReferentialStatus(
        refreshed_at=refreshed_at,
        instruments=session.exec(select(func.count()).select_from(Instrument)).one(),
        listings=session.exec(select(func.count()).select_from(Listing)).one(),
    )


def needs_refresh(session: Session, max_age: timedelta = REFRESH_MAX_AGE) -> bool:
    refreshed_at = referential_status(session).refreshed_at
    return refreshed_at is None or utc_now() - refreshed_at > max_age


def _set_meta(session: Session, key: str, value: str) -> None:
    meta = session.get(AppMeta, key)
    if meta is None:
        session.add(AppMeta(key=key, value=value))
    else:
        meta.value = value


# --- Recherche locale -------------------------------------------------------------------


def _like_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def search(session: Session, query: str, limit: int = 20) -> list[SearchHit]:
    """Recherche par nom (sans accents, mots dans n'importe quel ordre), ticker ou ISIN.

    Ordre : ISIN exact, ticker exact, nom qui commence par la saisie, mots qui commencent
    par la saisie, ticker qui commence par la saisie, puis le reste ; à égalité, marché
    principal avant Growth / Access, puis nom le plus court.
    """
    norm = normalize(query)
    if not norm:
        return []
    tokens = norm.split()
    compact = norm.replace(" ", "")
    code = query.strip().upper().replace(" ", "")

    by_name = and_(
        *(Instrument.search_name.like(f"%{_like_escape(t)}%", escape="\\") for t in tokens)
    )
    by_compact_name = func.replace(Instrument.search_name, " ", "").like(
        f"%{_like_escape(compact)}%", escape="\\"
    )
    by_ticker = Instrument.id.in_(
        select(Listing.instrument_id).where(
            Listing.ticker.like(f"{_like_escape(code)}%", escape="\\")
        )
    )
    statement = (
        select(Instrument, Listing)
        .outerjoin(
            Listing,
            and_(Listing.instrument_id == Instrument.id, Listing.is_pricing == True),  # noqa: E712
        )
        .where(or_(by_name, by_compact_name, by_ticker, Instrument.isin == code))
        .limit(500)
    )

    def rank(pair: tuple[Instrument, Listing | None]) -> tuple:
        instrument, listing = pair
        ticker = (listing.ticker or "") if listing else ""
        words = instrument.search_name.split()
        if instrument.isin == code:
            score = 0
        elif code in (ticker, ticker.split(".")[0]):
            score = 1
        elif instrument.search_name.startswith(norm):
            score = 2
        elif all(any(w.startswith(t) for w in words) for t in tokens):
            score = 3
        elif ticker.startswith(code):
            score = 4
        else:
            score = 5
        market_rank = _MIC_RANK.get(listing.mic, 2) if listing else 9
        return (score, market_rank, len(instrument.name), instrument.name)

    pairs = sorted(session.exec(statement).all(), key=rank)[:limit]
    return [_hit(instrument, listing) for instrument, listing in pairs]


def _hit(instrument: Instrument, listing: Listing | None) -> SearchHit:
    return SearchHit(
        instrument_id=instrument.id,
        name=instrument.name,
        isin=instrument.isin,
        kind=instrument.kind,
        ticker=listing.ticker if listing else None,
        mic=listing.mic if listing else None,
        market=listing.market if listing else None,
        currency=listing.currency if listing else None,
    )


def get_hit(session: Session, instrument_id: int) -> SearchHit | None:
    instrument = session.get(Instrument, instrument_id)
    if instrument is None:
        return None
    listing = session.exec(
        select(Listing).where(Listing.instrument_id == instrument_id, Listing.is_pricing == True)  # noqa: E712
    ).first()
    return _hit(instrument, listing)


# --- Recherche en ligne et ajout --------------------------------------------------------


def search_online(
    session: Session, query: str, provider: OnlineSearch, limit: int = 10
) -> list[OnlineHit]:
    query = query.strip()
    if not query:
        return []
    isin = query.upper() if is_isin(query) else None
    hits = []
    for candidate in provider.search(query, limit):
        known = session.exec(select(Listing).where(Listing.ticker == candidate.symbol)).first()
        if known is None and isin:
            instrument = session.exec(select(Instrument).where(Instrument.isin == isin)).first()
            known_id = instrument.id if instrument else None
        else:
            known_id = known.instrument_id if known else None
        hits.append(OnlineHit(candidate, isin, known_id))
    return hits


class UnknownCurrencyError(ValueError):
    pass


def add_from_online(
    session: Session,
    candidate: OnlineCandidate,
    provider: OnlineSearch,
    isin: str | None = None,
) -> SearchHit:
    """Ajoute au référentiel une valeur trouvée en ligne (idempotent).

    `isin` : à fournir seulement s'il est sûr (la recherche portait sur cet ISIN).
    """
    existing = session.exec(select(Listing).where(Listing.ticker == candidate.symbol)).first()
    if existing is not None:
        return get_hit(session, existing.instrument_id)

    if isin is not None and not is_isin(isin):
        raise ValueError(f"ISIN invalide : {isin}")
    instrument = (
        session.exec(select(Instrument).where(Instrument.isin == isin)).first() if isin else None
    )
    if instrument is None:
        instrument = Instrument(
            isin=isin,
            name=candidate.name,
            kind=candidate.kind,
            country=country_of_isin(isin),
            search_name=normalize(candidate.name),
        )
        session.add(instrument)
        session.flush()

    exchange = yahoo_exchange(candidate.exchange)
    same_place = session.exec(
        select(Listing).where(Listing.instrument_id == instrument.id, Listing.mic == exchange.mic)
    ).first()
    if same_place is not None:
        if same_place.ticker is None:
            same_place.ticker = candidate.symbol
            session.commit()
        return get_hit(session, instrument.id)

    currency = provider.currency(candidate.symbol)
    if currency is None:
        session.rollback()
        raise UnknownCurrencyError(f"Devise introuvable pour {candidate.symbol}")
    has_pricing = session.exec(
        select(Listing).where(Listing.instrument_id == instrument.id, Listing.is_pricing == True)  # noqa: E712
    ).first()
    session.add(
        Listing(
            instrument_id=instrument.id,
            mic=exchange.mic,
            ticker=candidate.symbol,
            currency=currency,
            is_pricing=has_pricing is None,
            market=exchange.label,
            source=ListingSource.YAHOO,
        )
    )
    session.commit()
    return get_hit(session, instrument.id)
