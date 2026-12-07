"""Énumérations partagées par le domaine et la base.

Les valeurs sont celles stockées en base : ne pas les renommer sans migration.
"""

from enum import StrEnum


class AccountKind(StrEnum):
    PEA = "PEA"
    CTO = "CTO"


class InstrumentKind(StrEnum):
    STOCK = "STOCK"
    ETF = "ETF"
    OTHER = "OTHER"


class TradeKind(StrEnum):
    OPENING = "OPENING"  # position d'ouverture saisie à la main (quantité x PRU frais inclus)
    BUY = "BUY"
    SELL = "SELL"


class Source(StrEnum):
    MANUAL = "MANUAL"
    FORTUNEO_PDF = "FORTUNEO_PDF"


class ListingSource(StrEnum):
    EURONEXT = "EURONEXT"  # référentiel Euronext téléchargé
    YAHOO = "YAHOO"  # trouvée par la recherche en ligne
    MANUAL = "MANUAL"


class DrawingKind(StrEnum):
    TREND = "TREND"  # ligne de tendance entre deux points
    HLINE = "HLINE"  # ligne horizontale à un prix


class BarInterval(StrEnum):
    M5 = "5m"
    D1 = "1d"
    W1 = "1wk"
