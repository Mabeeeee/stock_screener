"""Recherche en ligne des valeurs absentes du référentiel Euronext (NASDAQ, Stockholm…).

Derrière l'interface `OnlineSearch` pour pouvoir changer de source (ou la simuler en test).
Implémentation : la recherche Yahoo via yfinance.

Attention : Yahoo trouve bien une valeur à partir de son ISIN, mais l'ISIN qu'il annonce
pour un ticker est souvent faux. On ne retient donc un ISIN que s'il a servi à la recherche.
"""

from dataclasses import dataclass
from typing import Protocol

from stock_screener.domain.enums import InstrumentKind

_KINDS = {"EQUITY": InstrumentKind.STOCK, "ETF": InstrumentKind.ETF}


@dataclass(frozen=True)
class OnlineCandidate:
    symbol: str  # ticker yfinance : NBIS, SIVE.ST…
    name: str
    exchange: str  # code de place Yahoo : NMS, STO…
    exchange_label: str  # libellé Yahoo : NASDAQ, Stockholm…
    kind: InstrumentKind


class OnlineSearch(Protocol):
    def search(self, query: str, limit: int = 10) -> list[OnlineCandidate]: ...

    def currency(self, symbol: str) -> str | None: ...


class YahooSearch:
    """Recherche Yahoo (non officielle, peut casser : les erreurs remontent à l'appelant)."""

    def search(self, query: str, limit: int = 10) -> list[OnlineCandidate]:
        import yfinance as yf  # import tardif : long à charger, inutile hors ligne

        result = yf.Search(query, max_results=limit, news_count=0, lists_count=0)
        candidates = []
        for quote in result.quotes:
            kind = _KINDS.get(quote.get("quoteType", ""))
            symbol = quote.get("symbol")
            if kind is None or not symbol:
                continue  # indices, devises, contrats à terme…
            candidates.append(
                OnlineCandidate(
                    symbol=symbol,
                    name=quote.get("longname") or quote.get("shortname") or symbol,
                    exchange=quote.get("exchange", ""),
                    exchange_label=quote.get("exchDisp") or quote.get("exchange", ""),
                    kind=kind,
                )
            )
        return candidates

    def currency(self, symbol: str) -> str | None:
        import yfinance as yf

        try:
            currency = yf.Ticker(symbol).fast_info.currency
        except Exception:
            return None
        return currency or None  # tel quel : « GBp » (pence) n'est pas « GBP »
