"""Valorisation : quantités détenues à une date, cours « connus » à un instant, en euros.

Voir docs/calculs.md.

**Disponibilité des cours.** Pour valoriser le portefeuille à un instant passé sans tricher
(utiliser un cours qui n'était pas encore connu), chaque cours a une heure de disponibilité :
- barre 5 min : sa fin (début + 5 min) ;
- barre quotidienne d'une séance qui a des barres 5 min : en même temps que la dernière
  d'entre elles, et elle l'emporte. Pendant la séance, Yahoo la tient à jour en direct ;
  après la clôture, elle contient la clôture officielle (fixing), plus juste que la
  dernière barre 5 min ;
- barre quotidienne sans barres 5 min (historique) : à la fin de sa journée (minuit UTC du
  lendemain).
Le cours d'une valeur à un instant est le dernier cours disponible à cet instant
(`join_asof` de Polars). Ainsi, la valeur « maintenant » est exactement celle du dernier
cours affiché (voir `domain/quotes.py`).
"""

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal

import polars as pl

from stock_screener.domain.bars import Bar
from stock_screener.domain.positions import TradeEvent, TtfEvent, compute_positions

INTRADAY_LENGTH = timedelta(minutes=5)
_DAY = timedelta(days=1)

Series = list[tuple[datetime, float]]  # (disponible à, valeur), triée


def availability(daily: Iterable[Bar], intraday: Iterable[Bar]) -> Series:
    """Cours d'une cotation avec leur heure de disponibilité (voir le docstring du module)."""
    last_intraday: dict = {}
    rows = []
    for bar in intraday:
        available = bar.ts + INTRADAY_LENGTH
        rows.append((available, bar.close))
        day = bar.ts.date()
        if day not in last_intraday or available > last_intraday[day]:
            last_intraday[day] = available
    for bar in daily:
        day = bar.ts.date()
        if day in last_intraday:
            rows.append((last_intraday[day], bar.close))
        else:
            rows.append((bar.ts + _DAY, bar.close))
    rows.sort(key=lambda row: row[0])  # tri stable : à heure égale, la quotidienne reste après
    return rows


def asof(instants: list[datetime], series: Series) -> list[float | None]:
    """Dernière valeur disponible à chaque instant (`instants` dans n'importe quel ordre)."""
    if not instants:
        return []
    if not series:
        return [None] * len(instants)
    grid = pl.DataFrame(
        {"i": range(len(instants)), "t": instants},
        schema={"i": pl.Int64, "t": pl.Datetime("us", "UTC")},
    ).sort("t")
    values = (
        pl.DataFrame(series, schema={"t": pl.Datetime("us", "UTC"), "v": pl.Float64}, orient="row")
        .sort("t")
        .unique(subset="t", keep="last", maintain_order=True)
    )
    joined = grid.join_asof(values, on="t", strategy="backward").sort("i")
    return joined["v"].to_list()


@dataclass(frozen=True)
class PriceSource:
    """Cours d'une valeur et ce qu'il faut pour les passer en euros."""

    prices: Series  # en devise de cotation (éventuellement en centièmes : GBp)
    divisor: int = 1  # 100 pour une cotation en centièmes
    fx: Series | None = None  # unités de devise pour 1 € ; None pour l'euro


@dataclass(frozen=True)
class PricedAt:
    native: list[float | None]  # cours en devise de cotation
    eur: list[float | None]  # None : pas de cours (ou pas de taux de change) à cet instant


def price_at(source: PriceSource, instants: list[datetime]) -> PricedAt:
    native = asof(instants, source.prices)
    rates = asof(instants, source.fx) if source.fx is not None else [1.0] * len(instants)
    eur = [
        None if p is None or not r else p / source.divisor / r
        for p, r in zip(native, rates, strict=True)
    ]
    return PricedAt(native, eur)


@dataclass
class Holding:
    """Position d'une valeur, tous comptes confondus."""

    quantity: Decimal = Decimal(0)
    cost_eur: Decimal = Decimal(0)
    realized_pnl_eur: Decimal = Decimal(0)
    incomplete: bool = False
    anomalies: tuple[str, ...] = ()

    @property
    def pru(self) -> Decimal | None:
        return self.cost_eur / self.quantity if self.quantity else None


@dataclass(frozen=True)
class AccountEvents:
    trades: list[TradeEvent]
    ttfs: list[TtfEvent]


def holdings_at(
    accounts: Mapping[int, AccountEvents], as_of: datetime | None = None
) -> dict[int, Holding]:
    """Positions par valeur à une date, en additionnant les comptes (PRU combiné)."""
    total: dict[int, Holding] = defaultdict(Holding)
    for events in accounts.values():
        for instrument_id, p in compute_positions(events.trades, events.ttfs, as_of).items():
            h = total[instrument_id]
            h.quantity += p.quantity
            h.cost_eur += p.cost_eur
            h.realized_pnl_eur += p.realized_pnl_eur
            h.incomplete = h.incomplete or p.is_incomplete
            h.anomalies += tuple(a.message for a in p.anomalies)
    return dict(total)


def position_value(quantity: Decimal, cost_eur: Decimal, price_eur: float | None) -> float:
    """Valeur en euros ; sans cours, la position est comptée à son coût de revient."""
    if not quantity:
        return 0.0
    if price_eur is None:
        return float(cost_eur)
    return float(quantity) * price_eur
