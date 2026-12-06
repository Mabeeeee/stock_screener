"""Interface `PriceProvider` : historique de cours par ticker.

Une seule méthode, `history`, pour rester facile à remplacer (EODHD, FMP…) et à simuler en
test. Le dernier cours et la variation du jour se déduisent du cache (dernière barre 5m,
clôture quotidienne de la veille) : pas besoin d'une méthode « cotation » à part.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

from stock_screener.domain.bars import Bar
from stock_screener.domain.enums import BarInterval

# Intervalles demandés au fournisseur. L'hebdo est calculé à partir du quotidien.
FETCHED_INTERVALS = (BarInterval.M5, BarInterval.D1)


@dataclass
class FetchResult:
    """Barres par ticker, triées ; un ticker en échec est dans `errors`, pas dans `bars`.

    Un échec partiel ne bloque pas les autres tickers.
    """

    bars: dict[str, list[Bar]] = field(default_factory=dict)
    errors: dict[str, str] = field(default_factory=dict)


class PriceProvider(Protocol):
    name: str

    def history(
        self,
        tickers: list[str],
        interval: BarInterval,
        start: datetime,
        end: datetime | None = None,
    ) -> FetchResult:
        """Barres de `start` (inclus) à `end` (exclu, maintenant par défaut).

        Cours **non ajustés des dividendes** (comparables au PRU), ajustés des divisions.
        Horodatages selon la convention de `domain/bars.py`.
        """
        ...
