"""Places de cotation : libellés Euronext et codes Yahoo -> code MIC (ISO 10383).

Le suffixe Yahoo s'ajoute au symbole Euronext pour obtenir le ticker yfinance
(EL + .PA -> EL.PA).
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Market:
    mic: str
    yahoo_suffix: str
    rank: int  # préférence pour choisir la cotation de référence : plus petit = mieux


# Marchés Euronext retenus. Volontairement exclus : « Euronext Global Equity Market »,
# « Trading After Hours », « EuroTLX », « Euronext Expert Market » (cotations secondaires
# ou hors séance de valeurs déjà cotées ailleurs).
EURONEXT_MARKETS: dict[str, Market] = {
    "Euronext Paris": Market("XPAR", ".PA", 1),
    "Euronext Growth Paris": Market("ALXP", ".PA", 2),
    "Euronext Access Paris": Market("XMLI", ".PA", 3),
    "Euronext Amsterdam": Market("XAMS", ".AS", 1),
    "Euronext Brussels": Market("XBRU", ".BR", 1),
    "Euronext Growth Brussels": Market("ALXB", ".BR", 2),
    "Euronext Access Brussels": Market("MLXB", ".BR", 3),
    "Euronext Lisbon": Market("XLIS", ".LS", 1),
    "Euronext Growth Lisbon": Market("ALXL", ".LS", 2),
    "Euronext Access Lisbon": Market("ENXL", ".LS", 3),
    "Euronext Dublin": Market("XMSM", ".IR", 1),
    "Euronext Growth Dublin": Market("XESM", ".IR", 2),
    "Euronext Milan": Market("MTAA", ".MI", 1),
    "Euronext Growth Milan": Market("EXGM", ".MI", 2),
    "Oslo Børs": Market("XOSL", ".OL", 1),
    "Euronext Expand Oslo": Market("XOAS", ".OL", 2),
    "Euronext Growth Oslo": Market("MERK", ".OL", 2),
}

# Pays « naturel » de chaque place : une valeur française se cote d'abord à Paris.
MIC_COUNTRY = {
    "XPAR": "FR", "ALXP": "FR", "XMLI": "FR",
    "XAMS": "NL",
    "XBRU": "BE", "ALXB": "BE", "MLXB": "BE",
    "XLIS": "PT", "ALXL": "PT", "ENXL": "PT",
    "XMSM": "IE", "XESM": "IE",
    "MTAA": "IT", "EXGM": "IT",
    "XOSL": "NO", "XOAS": "NO", "MERK": "NO",
}  # fmt: skip


def split_euronext_markets(label: str) -> list[str]:
    """Une place par élément.

    « Euronext Growth Paris, Brussels » -> « Euronext Growth Paris », « Euronext Growth Brussels ».
    """
    first, *others = [part.strip() for part in label.split(",")]
    prefix = first.rsplit(" ", 1)[0] if " " in first else ""
    return [first, *(f"{prefix} {city}".strip() for city in others)]


@dataclass(frozen=True)
class YahooExchange:
    mic: str
    label: str


# Codes de place renvoyés par la recherche Yahoo. Inconnu -> MIC « YH:<code> ».
YAHOO_EXCHANGES: dict[str, YahooExchange] = {
    "PAR": YahooExchange("XPAR", "Euronext Paris"),
    "AMS": YahooExchange("XAMS", "Euronext Amsterdam"),
    "BRU": YahooExchange("XBRU", "Euronext Brussels"),
    "LIS": YahooExchange("XLIS", "Euronext Lisbon"),
    "MIL": YahooExchange("MTAA", "Euronext Milan"),
    "OSL": YahooExchange("XOSL", "Oslo Børs"),
    "ISE": YahooExchange("XMSM", "Euronext Dublin"),
    "NMS": YahooExchange("XNAS", "NASDAQ"),
    "NGM": YahooExchange("XNAS", "NASDAQ"),
    "NCM": YahooExchange("XNAS", "NASDAQ"),
    "NYQ": YahooExchange("XNYS", "NYSE"),
    "ASE": YahooExchange("XASE", "NYSE American"),
    "PCX": YahooExchange("ARCX", "NYSE Arca"),
    "BTS": YahooExchange("BATS", "Cboe BZX"),
    "PNK": YahooExchange("OTCM", "OTC Markets"),
    "STO": YahooExchange("XSTO", "Nasdaq Stockholm"),
    "CPH": YahooExchange("XCSE", "Nasdaq Copenhague"),
    "HEL": YahooExchange("XHEL", "Nasdaq Helsinki"),
    "GER": YahooExchange("XETR", "Xetra"),
    "FRA": YahooExchange("XFRA", "Francfort"),
    "MUN": YahooExchange("XMUN", "Munich"),
    "STU": YahooExchange("XSTU", "Stuttgart"),
    "LSE": YahooExchange("XLON", "Londres"),
    "EBS": YahooExchange("XSWX", "SIX Swiss Exchange"),
    "MCE": YahooExchange("XMAD", "Madrid"),
    "VIE": YahooExchange("XWBO", "Vienne"),
    "TOR": YahooExchange("XTSE", "Toronto"),
}


def yahoo_exchange(code: str) -> YahooExchange:
    return YAHOO_EXCHANGES.get(code, YahooExchange(f"YH:{code}", code))
