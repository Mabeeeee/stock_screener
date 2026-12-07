"""Indicateurs de marché d'une valeur, à partir des barres en cache (Python pur).

- Séance : ouverture, plus haut, plus bas, volume de la séance du dernier cours. La barre
  quotidienne si elle existe, sinon les barres 5 min de la séance (lundi matin…).
- 52 semaines : plus haut et plus bas des barres quotidiennes (mèches comprises) sur les
  364 derniers jours, séance en cours comprise.
- Volume moyen 3 mois : moyenne des volumes quotidiens connus sur les 3 derniers mois
  calendaires, séance en cours comprise (comme les sites de bourse). Les séances sans volume
  (None ou 0 : jour férié mal renseigné, indice…) sont ignorées.
"""

from calendar import monthrange
from dataclasses import dataclass
from datetime import date, timedelta

from stock_screener.domain.bars import Bar

WEEKS_52 = timedelta(weeks=52)
VOLUME_MONTHS = 3


@dataclass(frozen=True)
class SessionRange:
    day: date
    open: float
    high: float
    low: float
    volume: int | None


@dataclass(frozen=True)
class Extreme:
    price: float
    day: date


@dataclass(frozen=True)
class MarketStats:
    session: SessionRange | None
    high_52w: Extreme | None
    low_52w: Extreme | None
    avg_volume_3m: float | None
    volume_sessions: int  # séances prises dans la moyenne


def months_before(day: date, months: int) -> date:
    """Même jour, `months` mois plus tôt (borné à la fin du mois : 31 mai → 28/29 févr.)."""
    month_index = day.year * 12 + day.month - 1 - months
    year, month = divmod(month_index, 12)
    month += 1
    return date(year, month, min(day.day, monthrange(year, month)[1]))


def session_range(daily: list[Bar], intraday: list[Bar], day: date) -> SessionRange | None:
    bar = next((b for b in reversed(daily) if b.ts.date() == day), None)
    if bar is not None:
        return SessionRange(day, bar.open, bar.high, bar.low, bar.volume)
    bars = [b for b in intraday if b.ts.date() == day]
    if not bars:
        return None
    volumes = [b.volume for b in bars if b.volume is not None]
    return SessionRange(
        day,
        bars[0].open,
        max(b.high for b in bars),
        min(b.low for b in bars),
        sum(volumes) if volumes else None,
    )


def market_stats(
    daily: list[Bar], intraday: list[Bar], session_day: date | None, today: date
) -> MarketStats:
    """`daily` et `intraday` triés par date ; `session_day` : séance du dernier cours."""
    year = [b for b in daily if b.ts.date() > today - WEEKS_52]
    high = max(year, key=lambda b: b.high, default=None)
    low = min(year, key=lambda b: b.low, default=None)
    since = months_before(today, VOLUME_MONTHS)
    volumes = [b.volume for b in daily if b.ts.date() > since and b.volume]
    session = session_range(daily, intraday, session_day) if session_day else None
    return MarketStats(
        session=session,
        high_52w=Extreme(high.high, high.ts.date()) if high else None,
        low_52w=Extreme(low.low, low.ts.date()) if low else None,
        avg_volume_3m=sum(volumes) / len(volumes) if volumes else None,
        volume_sessions=len(volumes),
    )
