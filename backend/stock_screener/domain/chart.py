"""Graphique en chandeliers d'une valeur : barres selon la période, moyennes mobiles.

Voir docs/analyse.md. Règles :
- Jour : barres de 5 min de la dernière séance en cache ;
- Semaine : barres de 30 min (regroupement des 5 min) sur les 7 derniers jours ;
- 1 mois à YTD : barres quotidiennes ; 3 et 5 ans : barres hebdomadaires ;
- sans 5 min en cache, Jour et Semaine passent au quotidien (10 dernières séances) ;
- moyennes mobiles simples 10 / 50 / 100 / 200, à partir de 3 mois : en séances (quotidien)
  ou en semaines (3 et 5 ans). Elles sont calculées sur tout l'historique en cache, avant
  d'être coupées à la période : la MM200 est juste dès le premier jour affiché, si le cache
  remonte assez loin.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta

from stock_screener.domain.bars import Bar, weekly_from_daily
from stock_screener.domain.performance import Period, period_start
from stock_screener.domain.positions import PARIS

MA_LENGTHS = (10, 50, 100, 200)
MA_PERIODS = {Period.QUARTER, Period.HALF, Period.YTD, Period.THREE_YEARS, Period.FIVE_YEARS}
WEEKLY_PERIODS = {Period.THREE_YEARS, Period.FIVE_YEARS}
WEEK_SLOT = timedelta(minutes=30)
FALLBACK_SESSIONS = 10


@dataclass(frozen=True)
class MovingAverage:
    length: int
    values: list[float | None]  # une valeur par barre affichée ; None avant `length` barres


@dataclass(frozen=True)
class ChartData:
    interval: str  # "5m" | "30m" | "1d" | "1wk"
    bars: list[Bar]
    averages: list[MovingAverage]
    ma_unit: str | None  # "day" | "week" | None (pas de moyennes sur cette période)


def moving_average(closes: list[float], length: int) -> list[float | None]:
    """Moyenne mobile simple : moyenne des `length` dernières clôtures, None avant."""
    out: list[float | None] = []
    total = 0.0
    for i, close in enumerate(closes):
        total += close
        if i >= length:
            total -= closes[i - length]
        out.append(total / length if i >= length - 1 else None)
    return out


def resample(bars: list[Bar], step: timedelta) -> list[Bar]:
    """Regroupe des barres intraday par tranches de `step` (alignées sur l'heure UTC)."""
    out: list[Bar] = []
    seconds = step.total_seconds()
    for bar in bars:
        slot = datetime.fromtimestamp(bar.ts.timestamp() // seconds * seconds, tz=bar.ts.tzinfo)
        if out and out[-1].ts == slot:
            last = out[-1]
            volume = (
                None
                if last.volume is None and bar.volume is None
                else (last.volume or 0) + (bar.volume or 0)
            )
            out[-1] = Bar(
                slot, last.open, max(last.high, bar.high), min(last.low, bar.low), bar.close, volume
            )
        else:
            out.append(Bar(slot, bar.open, bar.high, bar.low, bar.close, bar.volume))
    return out


def chart_data(period: Period, now: datetime, daily: list[Bar], intraday: list[Bar]) -> ChartData:
    """`daily` : tout l'historique quotidien en cache ; `intraday` : le 5 min. Triés."""
    today = now.astimezone(PARIS).date()

    if period is Period.DAY and intraday:
        last_day = intraday[-1].ts.date()
        return ChartData("5m", [b for b in intraday if b.ts.date() == last_day], [], None)
    if period is Period.WEEK and intraday:
        since = today - timedelta(days=6)
        window = [b for b in intraday if b.ts.date() >= since]
        if window:
            return ChartData("30m", resample(window, WEEK_SLOT), [], None)
    if period in (Period.DAY, Period.WEEK):
        return ChartData("1d", daily[-FALLBACK_SESSIONS:], [], None)

    weekly = period in WEEKLY_PERIODS
    series = weekly_from_daily(daily) if weekly else daily
    start = period_start(period, today)
    # Hebdo : la semaine qui contient le premier jour est gardée (barre datée du lundi)
    first = start - timedelta(days=start.weekday()) if weekly else start
    keep = [i for i, b in enumerate(series) if b.ts.date() >= first]
    shown = [series[i] for i in keep]

    averages: list[MovingAverage] = []
    if period in MA_PERIODS and shown:
        closes = [b.close for b in series]
        offset = keep[0]
        for length in MA_LENGTHS:
            values = moving_average(closes, length)[offset:]
            averages.append(MovingAverage(length, values))
    return ChartData(
        "1wk" if weekly else "1d",
        shown,
        averages,
        ("week" if weekly else "day") if averages else None,
    )
