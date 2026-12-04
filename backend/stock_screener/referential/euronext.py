"""Liste des actions cotées sur Euronext : téléchargement et lecture du CSV public.

Source : l'export « Download » de https://live.euronext.com/fr/markets/equities
(mis à jour chaque séance, sans clé d'API). Seuls nom, ISIN, symbole, marché et devise
sont utilisés ; les cours du CSV sont ignorés (ils viennent du PriceProvider).
"""

import csv
import io
import urllib.parse
import urllib.request
from dataclasses import dataclass

from stock_screener.referential.markets import EURONEXT_MARKETS, Market, split_euronext_markets
from stock_screener.referential.normalize import is_isin

STOCKS_URL = "https://live.euronext.com/pd_es/data/stocks/download?mics=dm_all_stock"
EXPECTED_HEADER = ["Name", "ISIN", "Symbol", "Market", "Currency"]
TIMEOUT_S = 60


class EuronextFormatError(ValueError):
    """Le CSV n'a plus le format attendu : Euronext a changé son export."""


@dataclass(frozen=True)
class EuronextRow:
    isin: str
    name: str
    symbol: str
    market: str  # libellé d'une seule place, ex. « Euronext Growth Paris »
    currency: str
    venue: Market

    @property
    def ticker(self) -> str:
        """Ticker yfinance."""
        return f"{self.symbol}{self.venue.yahoo_suffix}"


def download() -> str:
    """Télécharge le CSV (≈ 450 Ko). Lève une exception réseau en cas d'échec."""
    data = urllib.parse.urlencode({"args[fmtValue]": "csv", "args[decimalSeparator]": "."}).encode()
    request = urllib.request.Request(
        STOCKS_URL, data=data, headers={"User-Agent": "Mozilla/5.0 (StockScreener)"}
    )
    with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:
        return response.read().decode("utf-8-sig")


def parse(text: str) -> list[EuronextRow]:
    """Lignes retenues du CSV : marchés connus, ISIN valide. Une ligne par place."""
    reader = csv.reader(io.StringIO(text.lstrip("﻿")), delimiter=";")
    header = next(reader, [])
    if header[: len(EXPECTED_HEADER)] != EXPECTED_HEADER:
        raise EuronextFormatError(f"En-tête inattendu : {header[:6]}")

    rows: list[EuronextRow] = []
    for record in reader:
        if len(record) < len(EXPECTED_HEADER):
            continue  # lignes d'information sous l'en-tête (« European Equities », date…)
        name, isin, symbol, market_label, currency = (v.strip() for v in record[:5])
        if not (name and symbol and is_isin(isin)):
            continue
        for label in split_euronext_markets(market_label):
            venue = EURONEXT_MARKETS.get(label)
            if venue is not None:
                rows.append(EuronextRow(isin, name, symbol, label, currency, venue))
    if not rows:
        raise EuronextFormatError("Aucune valeur reconnue dans le CSV")
    return rows
