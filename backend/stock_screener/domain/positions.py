"""Positions et PRU à partir du journal de transactions.

Méthode : coût moyen pondéré, frais inclus (convention Fortuneo et règle fiscale française).

- Achat / ouverture : coût += montant net (+ TTF répartie) ; quantité += q.
- Vente : le PRU ne bouge pas. On retire du coût la part vendue (coût x q / quantité) ;
  plus-value réalisée += net de la vente - cette part.
- Position revenue à zéro : coût remis à zéro, le prochain achat repart d'un PRU neuf.
- TTF (avis par valeur et par jour) : répartie sur les achats de la valeur ce jour-là, au
  prorata de leur montant net. Sans achat ce jour-là : ajoutée au coût et signalée.

Les transactions sont rejouées dans l'ordre chronologique (heure d'exécution, puis
référence), quel que soit l'ordre reçu. Aucun arrondi n'est fait ici : seulement à l'affichage.
Les fonctions travaillent sur un seul compte ; filtrer en amont.
"""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, time
from decimal import Decimal
from enum import StrEnum
from zoneinfo import ZoneInfo

from stock_screener.domain.enums import TradeKind

PARIS = ZoneInfo("Europe/Paris")
ZERO = Decimal(0)


def paris_date(moment: datetime) -> date:
    """Jour de bourse (heure de Paris) d'un horodatage."""
    return moment.astimezone(PARIS).date()


def paris_start_of_day(day: date) -> datetime:
    """Horodatage d'une transaction dont seule la date est connue (ouverture saisie)."""
    return datetime.combine(day, time.min, tzinfo=PARIS)


@dataclass(frozen=True)
class TradeEvent:
    """Ce dont le calcul a besoin d'une transaction."""

    id: int
    instrument_id: int
    kind: TradeKind
    executed_at: datetime  # avec fuseau
    quantity: Decimal
    net_eur: Decimal  # achat : débité (frais inclus) ; vente : crédité (frais déduits)
    source_ref: str | None = None
    date_known: bool = True  # False : ouverture sans date, entre au cours du marché

    def __post_init__(self) -> None:
        if self.executed_at.tzinfo is None:
            raise ValueError(f"Transaction {self.id} : horodatage sans fuseau")
        if self.quantity <= 0:
            raise ValueError(f"Transaction {self.id} : quantité {self.quantity} ≤ 0")


@dataclass(frozen=True)
class TtfEvent:
    instrument_id: int
    trade_date: date
    amount_eur: Decimal


class AnomalyKind(StrEnum):
    OVERSOLD = "OVERSOLD"  # vente supérieure à la quantité détenue : historique incomplet
    TTF_WITHOUT_BUY = "TTF_WITHOUT_BUY"  # TTF sans achat de la valeur ce jour-là


@dataclass(frozen=True)
class Anomaly:
    kind: AnomalyKind
    day: date
    message: str
    trade_id: int | None = None


@dataclass
class Position:
    instrument_id: int
    quantity: Decimal = ZERO
    cost_eur: Decimal = ZERO  # coût de revient des titres détenus, frais et TTF inclus
    realized_pnl_eur: Decimal = ZERO  # plus-values réalisées cumulées (net de frais)
    anomalies: list[Anomaly] = field(default_factory=list)

    @property
    def is_open(self) -> bool:
        return self.quantity > 0

    @property
    def pru(self) -> Decimal | None:
        """Prix de revient unitaire frais inclus ; None si la position est soldée."""
        return self.cost_eur / self.quantity if self.quantity else None

    @property
    def is_incomplete(self) -> bool:
        return any(a.kind is AnomalyKind.OVERSOLD for a in self.anomalies)


def compute_positions(
    trades: Iterable[TradeEvent],
    ttfs: Iterable[TtfEvent] = (),
    as_of: datetime | None = None,
) -> dict[int, Position]:
    """Positions par instrument (soldées comprises), éventuellement à une date passée."""
    trades = list(trades)
    ttfs = list(ttfs)
    if as_of is not None:
        trades = [t for t in trades if t.executed_at <= as_of]
        ttfs = [t for t in ttfs if t.trade_date <= paris_date(as_of)]

    by_instrument: dict[int, list[TradeEvent]] = defaultdict(list)
    for trade in trades:
        by_instrument[trade.instrument_id].append(trade)
    ttf_by_instrument: dict[int, list[TtfEvent]] = defaultdict(list)
    for ttf in ttfs:
        ttf_by_instrument[ttf.instrument_id].append(ttf)

    return {
        instrument_id: _replay(
            instrument_id, by_instrument.get(instrument_id, []), ttf_by_instrument[instrument_id]
        )
        for instrument_id in by_instrument.keys() | ttf_by_instrument.keys()
    }


def _replay(instrument_id: int, trades: list[TradeEvent], ttfs: list[TtfEvent]) -> Position:
    position = Position(instrument_id)
    extra_cost, orphan_ttfs = _allocate_ttf(trades, ttfs)

    # Une TTF orpheline s'applique en fin de journée : après toutes les transactions du jour.
    # Clé de tri : (horodatage, transaction avant TTF, référence, id) ; l'événement en dernier.
    timeline: list[tuple[datetime, int, str, int, TradeEvent | TtfEvent]] = [
        (t.executed_at, 0, t.source_ref or "", t.id, t) for t in trades
    ]
    timeline += [
        (datetime.combine(t.trade_date, time.max, tzinfo=PARIS), 1, "", i, t)
        for i, t in enumerate(orphan_ttfs)
    ]
    timeline.sort(key=lambda item: item[:4])

    for *_, event in timeline:
        if isinstance(event, TtfEvent):
            _apply_orphan_ttf(position, event)
        elif event.kind is TradeKind.SELL:
            _apply_sell(position, event)
        else:
            position.quantity += event.quantity
            position.cost_eur += event.net_eur + extra_cost.get(event.id, ZERO)
    return position


def _allocate_ttf(
    trades: list[TradeEvent], ttfs: list[TtfEvent]
) -> tuple[dict[int, Decimal], list[TtfEvent]]:
    """Répartit chaque TTF sur les achats du jour ; renvoie (surcoût par achat, orphelines)."""
    buys_by_day: dict[date, list[TradeEvent]] = defaultdict(list)
    for trade in trades:
        if trade.kind is TradeKind.BUY:
            buys_by_day[paris_date(trade.executed_at)].append(trade)

    extra: dict[int, Decimal] = defaultdict(lambda: ZERO)
    orphans = []
    for ttf in ttfs:
        buys = buys_by_day.get(ttf.trade_date)
        if not buys:
            orphans.append(ttf)
            continue
        total = sum((b.net_eur for b in buys), ZERO)
        allocated = ZERO
        for buy in buys[:-1]:
            share = ttf.amount_eur * buy.net_eur / total
            extra[buy.id] += share
            allocated += share
        extra[buys[-1].id] += ttf.amount_eur - allocated  # la somme retombe exactement
    return extra, orphans


def _apply_sell(position: Position, sell: TradeEvent) -> None:
    held = position.quantity
    if sell.quantity > held:
        position.anomalies.append(
            Anomaly(
                AnomalyKind.OVERSOLD,
                paris_date(sell.executed_at),
                f"Vente de {sell.quantity} titres pour {held} détenus : "
                "historique incomplet (saisir une position d'ouverture ?)",
                trade_id=sell.id,
            )
        )
    if held == 0:
        return  # rien à solder : le coût des titres vendus est inconnu
    sold = min(sell.quantity, held)
    cost_out = position.cost_eur if sold == held else position.cost_eur * sold / held
    # Vente partielle couverte : seule la part du produit correspondant aux titres connus compte.
    proceeds = sell.net_eur if sold == sell.quantity else sell.net_eur * sold / sell.quantity
    position.realized_pnl_eur += proceeds - cost_out
    position.quantity = held - sold
    position.cost_eur = ZERO if position.quantity == 0 else position.cost_eur - cost_out


def _apply_orphan_ttf(position: Position, ttf: TtfEvent) -> None:
    position.anomalies.append(
        Anomaly(
            AnomalyKind.TTF_WITHOUT_BUY,
            ttf.trade_date,
            f"TTF de {ttf.amount_eur} € sans achat de la valeur ce jour-là",
        )
    )
    if position.quantity > 0:
        position.cost_eur += ttf.amount_eur
    else:
        position.realized_pnl_eur -= ttf.amount_eur  # rien à quoi l'imputer : c'est une charge
