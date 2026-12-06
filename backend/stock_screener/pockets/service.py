"""Poches : composition (création, modification, suppression) et chiffres (voir docs/poches.md).

Une poche est un nom et une liste de valeurs ; une valeur peut être dans plusieurs poches, et
une valeur peut y être **sans être détenue** (suivie). Une poche ne contient pas de
transactions : ses chiffres sont ceux du portefeuille limités à ses valeurs
(`portfolio.service`, filtre `instrument_ids`). Une valeur non détenue n'entre ni dans la
valeur ni dans la performance de la poche ; une valeur vendue garde son historique (courbe,
plus-value réalisée).
"""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func
from sqlmodel import Session, col, delete, select

from stock_screener.db.models import Instrument, Listing, Pocket, PocketMember, Trade
from stock_screener.db.types import utc_now
from stock_screener.domain.performance import Period
from stock_screener.portfolio import service as portfolio_service
from stock_screener.portfolio.service import PortfolioSummary, PositionLine
from stock_screener.prices import service as prices
from stock_screener.prices.sessions import is_stale

NAME_MAX = 60
SPARK_POINTS = 60


class PocketError(ValueError):
    """Opération refusée (message lisible, affiché tel quel)."""


# --- Composition -----------------------------------------------------------------------


def list_pockets(session: Session) -> list[Pocket]:
    """Dans l'ordre d'affichage : ordre de création (`sort_order`)."""
    return list(session.exec(select(Pocket).order_by(col(Pocket.sort_order), col(Pocket.id))).all())


def member_ids(session: Session, pocket_id: int) -> list[int]:
    return list(
        session.exec(
            select(PocketMember.instrument_id).where(PocketMember.pocket_id == pocket_id)
        ).all()
    )


def get_pocket(session: Session, pocket_id: int) -> Pocket:
    pocket = session.get(Pocket, pocket_id)
    if pocket is None:
        raise PocketError(f"Poche {pocket_id} inconnue")
    return pocket


def _clean_name(session: Session, name: str, exclude_id: int | None = None) -> str:
    name = " ".join(name.split())
    if not name:
        raise PocketError("Nom de la poche obligatoire")
    if len(name) > NAME_MAX:
        raise PocketError(f"Nom trop long ({NAME_MAX} caractères au plus)")
    same = session.exec(select(Pocket).where(func.lower(Pocket.name) == name.lower())).first()
    if same is not None and same.id != exclude_id:
        raise PocketError(f"La poche « {same.name} » existe déjà")
    return name


def _check_values(session: Session, instrument_ids: list[int]) -> list[int]:
    ids = list(dict.fromkeys(instrument_ids))  # sans doublon, dans l'ordre
    if not ids:
        raise PocketError("Choisis au moins une valeur")
    for iid in ids:
        instrument = session.get(Instrument, iid)
        if instrument is None:
            raise PocketError(f"Valeur {iid} inconnue")
        pricing = session.exec(
            select(Listing.id).where(
                Listing.instrument_id == iid, col(Listing.is_pricing).is_(True)
            )
        ).first()
        if pricing is None:
            raise PocketError(f"{instrument.name} n'a pas de cotation de référence")
    return ids


def create_pocket(session: Session, name: str, instrument_ids: list[int]) -> Pocket:
    name = _clean_name(session, name)
    ids = _check_values(session, instrument_ids)
    last = session.exec(select(func.max(Pocket.sort_order))).one()
    pocket = Pocket(name=name, sort_order=(last or 0) + 1)
    session.add(pocket)
    session.flush()
    session.add_all(PocketMember(pocket_id=pocket.id, instrument_id=iid) for iid in ids)
    session.commit()
    session.refresh(pocket)
    return pocket


def update_pocket(session: Session, pocket_id: int, name: str, instrument_ids: list[int]) -> Pocket:
    """Nouveau nom et nouvelle composition (remplace l'ancienne)."""
    pocket = get_pocket(session, pocket_id)
    pocket.name = _clean_name(session, name, exclude_id=pocket_id)
    ids = _check_values(session, instrument_ids)
    session.exec(delete(PocketMember).where(col(PocketMember.pocket_id) == pocket_id))
    session.add_all(PocketMember(pocket_id=pocket_id, instrument_id=iid) for iid in ids)
    session.add(pocket)
    session.commit()
    session.refresh(pocket)
    return pocket


def add_member(session: Session, pocket_id: int, instrument_id: int) -> None:
    """Ajoute une valeur à une poche (sans effet si elle y est déjà)."""
    get_pocket(session, pocket_id)
    _check_values(session, [instrument_id])
    if session.get(PocketMember, (pocket_id, instrument_id)) is None:
        session.add(PocketMember(pocket_id=pocket_id, instrument_id=instrument_id))
        session.commit()


def delete_pocket(session: Session, pocket_id: int) -> None:
    """Supprime la poche et ses appartenances ; les transactions ne sont pas touchées."""
    pocket = get_pocket(session, pocket_id)
    session.exec(delete(PocketMember).where(col(PocketMember.pocket_id) == pocket_id))
    session.delete(pocket)
    session.commit()


# --- Cartes ----------------------------------------------------------------------------


@dataclass(frozen=True)
class PocketCard:
    id: int
    name: str
    instrument_ids: list[int]
    count: int  # valeurs de la poche
    held: int  # dont détenues
    value_eur: float
    gain_eur: float  # sur la période, achats et ventes neutralisés
    return_pct: float | None  # sur la période ; None sans historique
    spark: list[float]  # performance cumulée (ratio), au plus SPARK_POINTS points


def _downsample(values: list[float], size: int = SPARK_POINTS) -> list[float]:
    """Garde `size` points régulièrement espacés, le premier et le dernier compris."""
    if len(values) <= size:
        return values
    step = (len(values) - 1) / (size - 1)
    return [values[round(i * step)] for i in range(size)]


def cards(session: Session, period: Period, now: datetime | None = None) -> list[PocketCard]:
    now = now or utc_now()
    result = []
    for pocket in list_pockets(session):
        ids = member_ids(session, pocket.id)
        view = portfolio_service.portfolio(session, now, set(ids))
        perf = portfolio_service.performance(session, period, set(ids), now)
        # Une poche qui n'a rien détenu sur la période a une courbe plate à 0 : pas de données
        has_curve = len(perf.points) >= 2 and any(p.value_eur for p in perf.points)
        result.append(
            PocketCard(
                id=pocket.id,
                name=pocket.name,
                instrument_ids=ids,
                count=len(ids),
                held=len(view.positions),
                value_eur=view.summary.value_eur,
                gain_eur=perf.gain_eur if has_curve else 0.0,
                return_pct=perf.return_pct if has_curve else None,
                spark=_downsample([p.return_pct for p in perf.points]) if has_curve else [],
            )
        )
    return result


# --- Détail ----------------------------------------------------------------------------


@dataclass(frozen=True)
class WatchLine:
    """Valeur de la poche non détenue : suivie (jamais achetée) ou vendue entièrement."""

    instrument_id: int
    name: str
    listing_id: int | None
    ticker: str | None
    currency: str | None
    price: float | None  # devise de cotation
    price_as_of: datetime | None
    stale: bool
    day_change_pct: float | None
    sold: bool  # détenue autrefois


@dataclass(frozen=True)
class PocketDetail:
    id: int
    name: str
    instrument_ids: list[int]
    summary: PortfolioSummary  # valeurs détenues de la poche ; poids relatifs à la poche
    portfolio_weight: float | None  # valeur de la poche / valeur du portefeuille
    positions: list[PositionLine]
    watch: list[WatchLine]


def detail(session: Session, pocket_id: int, now: datetime | None = None) -> PocketDetail:
    now = now or utc_now()
    pocket = get_pocket(session, pocket_id)
    ids = member_ids(session, pocket_id)
    view = portfolio_service.portfolio(session, now, set(ids))
    total = portfolio_service.portfolio(session, now).summary.value_eur
    held = {p.instrument_id for p in view.positions}
    traded = set(
        session.exec(
            select(Trade.instrument_id).where(col(Trade.instrument_id).in_(ids)).distinct()
        ).all()
    )
    watch = sorted(
        (_watch_line(session, iid, iid in traded, now) for iid in ids if iid not in held),
        key=lambda w: w.name.lower(),
    )
    return PocketDetail(
        id=pocket.id,
        name=pocket.name,
        instrument_ids=ids,
        summary=view.summary,
        portfolio_weight=view.summary.value_eur / total if total else None,
        positions=view.positions,
        watch=watch,
    )


def _watch_line(session: Session, instrument_id: int, sold: bool, now: datetime) -> WatchLine:
    instrument = session.get(Instrument, instrument_id)
    listing = session.exec(
        select(Listing).where(
            Listing.instrument_id == instrument_id, col(Listing.is_pricing).is_(True)
        )
    ).first()
    quote = prices.latest_quote(session, listing.id, now) if listing and listing.id else None
    return WatchLine(
        instrument_id=instrument_id,
        name=instrument.name if instrument else "?",
        listing_id=listing.id if listing else None,
        ticker=listing.ticker if listing else None,
        currency=listing.currency if listing else None,
        price=quote.price if quote else None,
        price_as_of=quote.as_of if quote else None,
        stale=bool(listing and is_stale(listing.mic, listing.ticker, quote and quote.as_of, now)),
        day_change_pct=quote.change_pct if quote else None,
        sold=sold,
    )
