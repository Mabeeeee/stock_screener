"""`PriceProvider` sur yfinance (Yahoo Finance, non officiel, différé d'environ 15 min).

- Un seul appel groupé par lot de tickers (moins de risques d'être limité par Yahoo).
- Échec de l'appel entier (réseau, limitation) : nouvelles tentatives espacées, puis erreur
  pour chaque ticker. Ticker sans données : erreur pour ce ticker seulement.
- `auto_adjust=False` et colonne `Close` (pas `Adj Close`) : cours réellement traités,
  ajustés des divisions par Yahoo mais pas des dividendes.
"""

import logging
import math
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from stock_screener.domain.bars import Bar, session_ts
from stock_screener.domain.enums import BarInterval
from stock_screener.providers.prices import FetchResult

log = logging.getLogger(__name__)

NO_DATA = "aucune donnée (ticker inconnu ou retiré de la cote ?)"
_PRICE_COLUMNS = ["Open", "High", "Low", "Close"]

Download = Callable[[list[str], BarInterval, datetime, datetime | None], object]


def _yf_download(tickers, interval, start, end):
    import yfinance as yf  # import tardif : long à charger, inutile hors ligne

    if interval is BarInterval.D1:
        # En quotidien, yfinance interprète les dates dans le fuseau de chaque place : on
        # passe des dates, avec un jour de marge (la barre de Paris du 3 commence le 2 à 23h UTC).
        start = (start - timedelta(days=1)).date().isoformat()
        end = end.date().isoformat() if end else None
    return yf.download(
        tickers,
        interval=interval.value,
        start=start,
        end=end,
        auto_adjust=False,
        actions=False,
        group_by="ticker",
        multi_level_index=True,
        progress=False,
        threads=True,
    )


class YFinanceProvider:
    name = "yfinance"

    def __init__(
        self,
        download: Download = _yf_download,
        retries: int = 2,
        backoff: float = 2.0,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self._download = download
        self._retries = retries
        self._backoff = backoff
        self._sleep = sleep

    def history(
        self,
        tickers: list[str],
        interval: BarInterval,
        start: datetime,
        end: datetime | None = None,
    ) -> FetchResult:
        if interval not in (BarInterval.M5, BarInterval.D1):
            raise ValueError(f"Intervalle non demandé au fournisseur : {interval}")
        tickers = list(dict.fromkeys(tickers))
        if not tickers:
            return FetchResult()
        for attempt in range(self._retries + 1):
            try:
                frame = self._download(tickers, interval, start, end)
                break
            except Exception as exc:
                if attempt < self._retries:
                    delay = self._backoff * 2**attempt
                    log.warning("yfinance : %s ; nouvel essai dans %.0f s", exc, delay)
                    self._sleep(delay)
                    continue
                return FetchResult(errors={t: f"échec du téléchargement : {exc}" for t in tickers})
        return frame_to_result(frame, tickers, interval)


def frame_to_result(frame, tickers: list[str], interval: BarInterval) -> FetchResult:
    """Convertit le DataFrame de `yf.download` (colonnes `(ticker, champ)`) en barres."""
    result = FetchResult()
    multi = getattr(frame.columns, "nlevels", 1) > 1
    available = set(frame.columns.get_level_values(0)) if multi else set()
    for ticker in tickers:
        if multi:
            if ticker not in available:
                result.errors[ticker] = NO_DATA
                continue
            sub = frame[ticker]
        else:
            sub = frame  # un seul ticker, sans niveau de colonnes
        sub = sub.dropna(subset=_PRICE_COLUMNS)  # jours fériés d'une place dans un lot mixte
        if sub.empty:
            result.errors[ticker] = NO_DATA
            continue
        result.bars[ticker] = [
            Bar(
                ts=_bar_ts(index, interval),
                open=float(row.Open),
                high=float(row.High),
                low=float(row.Low),
                close=float(row.Close),
                volume=_volume(row.Volume) if "Volume" in sub.columns else None,
            )
            for index, row in zip(sub.index, sub.itertuples(index=False), strict=True)
        ]
        result.bars[ticker].sort(key=lambda b: b.ts)
    return result


def _bar_ts(index, interval: BarInterval) -> datetime:
    moment = index.to_pydatetime()
    if interval is BarInterval.M5:
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=UTC)
        return moment.astimezone(UTC).replace(microsecond=0)
    # Quotidien : date de séance dans le fuseau de la place (ou date nue d'un lot mixte).
    return session_ts(moment.date())


def _volume(value) -> int | None:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    return int(value)
