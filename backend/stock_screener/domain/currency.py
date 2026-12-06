"""Devises : sous-unités de cotation et taux de change.

Convention des taux (identique à `trade.fx_rate`) : unités de devise pour 1 €.
Un cours en USD se convertit donc en euros en le divisant par le taux EUR/USD.
"""

BASE_CURRENCY = "EUR"

# Devises cotées en centièmes (Yahoo) : devise principale et diviseur.
# Londres cote en pence (« GBp »), Tel-Aviv en agorot, Johannesburg en cents.
MINOR_UNITS: dict[str, tuple[str, int]] = {
    "GBp": ("GBP", 100),
    "GBX": ("GBP", 100),
    "ILA": ("ILS", 100),
    "ZAc": ("ZAR", 100),
}


def major_currency(currency: str) -> tuple[str, int]:
    """Devise principale et diviseur : `GBp` → (`GBP`, 100), `USD` → (`USD`, 1)."""
    return MINOR_UNITS.get(currency, (currency.upper(), 1))


def fx_ticker(currency: str) -> str:
    """Ticker Yahoo du taux EUR/devise : `USD` → `EURUSD=X` (dollars pour 1 €)."""
    return f"{BASE_CURRENCY}{currency}=X"
