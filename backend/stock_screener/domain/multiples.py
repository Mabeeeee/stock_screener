"""Valorisation : capitalisation, valeur d'entreprise et multiples (Python pur, testé).

Pour chaque exercice, le cours retenu est la dernière clôture connue à la date de clôture
des comptes ; la colonne « Actuel » utilise le dernier cours et les comptes du dernier
exercice. Les cours sont convertis dans la **devise des comptes** avant tout calcul.

Deux précautions :
- **divisions d'actions** : Yahoo ajuste les cours passés, pas le nombre d'actions des
  comptes. Un rapport entre le nombre d'actions d'un exercice et celui du dernier exercice
  proche d'un entier (2, 3, 10…) ou de son inverse est lu comme une division : on
  prend alors le nombre d'actions du dernier exercice ;
- un multiple dont le dénominateur est nul ou négatif vaut None (« n.s. »), sauf les
  rendements (free cash-flow ou dividende / capitalisation), qui gardent leur signe.

Voir docs/recherche.md.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from stock_screener.domain.currency import BASE_CURRENCY, major_currency
from stock_screener.domain.fundamentals import Profile
from stock_screener.providers import fundamentals as f
from stock_screener.providers.fundamentals import FiscalYear

# Clés de l'API (libellés dans frontend/src/lib/research.ts)
MARKET_CAP = "market_cap"  # montant, devise des comptes
ENTERPRISE_VALUE = "enterprise_value"  # montant : capitalisation + dette nette
PER = "per"  # capitalisation / résultat net (= cours / BPA)
EV_TO_EBITDA = "ev_to_ebitda"
FCF_YIELD = "fcf_yield"  # free cash-flow / capitalisation
PRICE_TO_BOOK = "price_to_book"  # capitalisation / capitaux propres
DIVIDEND_YIELD = "dividend_yield"  # dividendes versés dans l'exercice / capitalisation

AMOUNT_KEYS = frozenset({MARKET_CAP, ENTERPRISE_VALUE})

ROWS = {
    Profile.INDUSTRIAL: (
        MARKET_CAP,
        ENTERPRISE_VALUE,
        PER,
        EV_TO_EBITDA,
        FCF_YIELD,
        PRICE_TO_BOOK,
        DIVIDEND_YIELD,
    ),
    Profile.FINANCIAL: (MARKET_CAP, PER, PRICE_TO_BOOK, DIVIDEND_YIELD),
}
NOT_APPLICABLE = {
    Profile.INDUSTRIAL: (),
    Profile.FINANCIAL: (ENTERPRISE_VALUE, EV_TO_EBITDA, FCF_YIELD),
}

# Une clôture plus ancienne que cela avant la date demandée n'est pas retenue
MAX_PRICE_GAP = timedelta(days=10)
SPLIT_TOLERANCE = 0.05  # écart relatif à un entier pour reconnaître une division

Series = Sequence[tuple[date, float]]  # triée par date


def value_at(series: Series, day: date, max_gap: timedelta = MAX_PRICE_GAP) -> float | None:
    """Dernière valeur connue au jour `day` (incluse), si elle n'a pas plus de `max_gap`."""
    found = None
    for when, value in series:
        if when > day:
            break
        found = (when, value)
    if found is None or day - found[0] > max_gap:
        return None
    return found[1]


def convert(
    price: float | None,
    quote_currency: str | None,
    accounts_currency: str | None,
    rate: Callable[[str], float | None],
) -> float | None:
    """Cours en devise de cotation → devise des comptes.

    `rate(devise)` : unités de la devise pour 1 € (convention de `fx_bar`), None si inconnu.
    `GBp` (pence) est d'abord ramené en livres.
    """
    if price is None:
        return None
    if quote_currency is None or accounts_currency is None:
        return price
    major, divisor = major_currency(quote_currency)
    price = price / divisor
    target, _ = major_currency(accounts_currency)
    if major == target:
        return price
    from_rate = 1.0 if major == BASE_CURRENCY else rate(major)
    to_rate = 1.0 if target == BASE_CURRENCY else rate(target)
    if not from_rate or not to_rate:
        return None
    return price / from_rate * to_rate


def _is_split(shares: float, latest: float) -> bool:
    ratio = max(shares, latest) / min(shares, latest)
    if ratio < 1.5:
        return False
    return abs(ratio - round(ratio)) <= SPLIT_TOLERANCE * ratio


def shares_basis(years: list[FiscalYear]) -> list[float | None]:
    """Nombre d'actions retenu par exercice (celui du dernier exercice après une division)."""
    latest = next((y.values[f.SHARES] for y in reversed(years) if y.values.get(f.SHARES)), None)
    out: list[float | None] = []
    for y in years:
        shares = y.values.get(f.SHARES)
        if shares is None or shares <= 0:
            out.append(None)
        elif latest and latest > 0 and _is_split(shares, latest):
            out.append(latest)
        else:
            out.append(shares)
    return out


def _ratio(num: float | None, den: float | None) -> float | None:
    if num is None or den is None or den <= 0:
        return None
    return num / den


def _yield(num: float | None, cap: float | None) -> float | None:
    if num is None or cap is None or cap <= 0:
        return None
    return num / cap


def _one(values: dict[str, float], price: float | None, shares: float | None) -> dict:
    v = values.get
    cap = price * shares if price is not None and shares else None
    ev = cap + v(f.NET_DEBT) if cap is not None and v(f.NET_DEBT) is not None else None
    return {
        MARKET_CAP: cap,
        ENTERPRISE_VALUE: ev,
        PER: _ratio(cap, v(f.NET_INCOME)),
        EV_TO_EBITDA: _ratio(ev, v(f.EBITDA)) if ev is not None and ev > 0 else None,
        FCF_YIELD: _yield(v(f.FREE_CASH_FLOW), cap),
        PRICE_TO_BOOK: _ratio(cap, v(f.EQUITY)),
        DIVIDEND_YIELD: _yield(v(f.DIVIDENDS_PAID), cap),
    }


@dataclass(frozen=True)
class Multiples:
    by_year: dict[str, list[float | None]]  # une valeur par exercice
    current: dict[str, float | None]  # au dernier cours, comptes du dernier exercice


def multiples(
    years: list[FiscalYear],
    year_prices: list[float | None],
    current_price: float | None,
) -> Multiples:
    """`year_prices[i]` : cours à la clôture de `years[i]`, déjà en devise des comptes."""
    keys = ROWS[Profile.INDUSTRIAL]
    by_year: dict[str, list[float | None]] = {k: [] for k in keys}
    shares = shares_basis(years)
    for year, price, n in zip(years, year_prices, shares, strict=True):
        for k, value in _one(year.values, price, n).items():
            by_year[k].append(value)
    if years and current_price is not None:
        current = _one(years[-1].values, current_price, shares[-1])
    else:
        current = dict.fromkeys(keys)
    return Multiples(by_year, current)
