"""Barres de cours (OHLCV) et passage du quotidien à l'hebdomadaire.

Convention d'horodatage (voir docs/cours.md) :
- intraday (5m) : instant réel du début de la barre, en UTC ;
- quotidien et hebdo : date de séance de la place à minuit UTC (`2026-12-04T00:00:00Z`).
  Minuit à Paris tomberait la veille en UTC (23:00Z) : source d'erreurs, donc on ne l'utilise pas.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time

import polars as pl


@dataclass(frozen=True)
class Bar:
    ts: datetime  # UTC, avec fuseau ; voir la convention ci-dessus
    open: float
    high: float
    low: float
    close: float
    volume: int | None = None


def session_ts(day: date) -> datetime:
    """Horodatage d'une barre quotidienne ou hebdomadaire."""
    return datetime.combine(day, time.min, tzinfo=UTC)


def weekly_from_daily(daily: Iterable[Bar]) -> list[Bar]:
    """Regroupe des barres quotidiennes par semaine (lundi → dimanche), avec Polars.

    La barre d'une semaine est datée du lundi, même si la première séance est plus tardive
    (jour férié). La semaine en cours est incluse, incomplète. Volume : somme des volumes
    connus, None si aucun ne l'est.
    """
    rows = [(b.ts, b.open, b.high, b.low, b.close, b.volume) for b in daily]
    if not rows:
        return []
    frame = pl.DataFrame(
        rows,
        schema={
            "ts": pl.Datetime("us", "UTC"),
            "open": pl.Float64,
            "high": pl.Float64,
            "low": pl.Float64,
            "close": pl.Float64,
            "volume": pl.Int64,
        },
        orient="row",
    ).sort("ts")
    volume = pl.col("volume")
    weekly = frame.group_by_dynamic("ts", every="1w", label="left", start_by="monday").agg(
        pl.col("open").first(),
        pl.col("high").max(),
        pl.col("low").min(),
        pl.col("close").last(),
        pl.when(volume.null_count() == pl.len()).then(None).otherwise(volume.sum()).alias("volume"),
    )
    return [
        Bar(
            ts=row["ts"].replace(tzinfo=UTC),
            open=row["open"],
            high=row["high"],
            low=row["low"],
            close=row["close"],
            volume=row["volume"],
        )
        for row in weekly.iter_rows(named=True)
    ]
