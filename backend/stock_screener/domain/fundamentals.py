"""Santé financière : indicateurs dérivés des comptes annuels (Python pur, testé).

Entrée : exercices du plus ancien au plus récent, postes bruts (`providers/fundamentals.py`).
Sortie : les lignes à afficher selon le profil de la société, avec les ratios calculés.

Deux profils :
- **industriel** (cas général) : CA, EBITDA, dette nette, free cash-flow et leurs ratios ;
- **financier** (banques, assurances) : EBITDA, dette nette et free cash-flow n'y ont pas de
  sens (la dette est la matière première d'une banque). Ces lignes sont déclarées « non
  applicables » ; on montre ce qui reste parlant (PNB, marge d'intérêts, ROE, fonds propres
  sur total de bilan…).

Un ratio dont le dénominateur est nul ou négatif vaut None (« n.s. » à l'écran), sauf
mention contraire. Voir docs/recherche.md.
"""

from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from stock_screener.providers import fundamentals as f
from stock_screener.providers.fundamentals import FiscalYear

# Ratios (clés de l'API, libellés dans frontend/src/lib/research.ts)
REVENUE_GROWTH = "revenue_growth"  # croissance du CA sur un an
EBITDA_MARGIN = "ebitda_margin"
EBIT_MARGIN = "ebit_margin"  # marge opérationnelle
NET_MARGIN = "net_margin"
NET_DEBT_TO_EBITDA = "net_debt_to_ebitda"  # levier, en nombre d'années d'EBITDA
FCF_CONVERSION = "fcf_conversion"  # free cash-flow / résultat net
CAPEX_TO_REVENUE = "capex_to_revenue"  # investissements / CA
ROE = "roe"  # résultat net / capitaux propres
EQUITY_TO_ASSETS = "equity_to_assets"  # capitaux propres / total de bilan
EPS = "eps"  # bénéfice par action, devise des comptes
PAYOUT = "payout"  # dividendes versés dans l'année / résultat net de l'année


class Profile(StrEnum):
    INDUSTRIAL = "industrial"
    FINANCIAL = "financial"


class Leverage(StrEnum):
    """Lecture de dette nette / EBITDA (code couleur)."""

    NET_CASH = "net_cash"  # trésorerie nette (dette nette négative)
    LOW = "low"  # < 2 : confortable
    MODERATE = "moderate"  # 2 à 3,5
    HIGH = "high"  # > 3,5 : tendu


LEVERAGE_LOW = 2.0
LEVERAGE_HIGH = 3.5

# Lignes affichées, dans l'ordre, selon le profil
AMOUNTS = {
    Profile.INDUSTRIAL: (
        f.REVENUE,
        f.EBITDA,
        f.EBIT,
        f.NET_INCOME,
        f.OPERATING_CASH_FLOW,
        f.CAPEX,
        f.FREE_CASH_FLOW,
        f.NET_DEBT,
        f.TOTAL_DEBT,
        f.LEASES,
        f.CASH,
        f.EQUITY,
        f.DIVIDENDS_PAID,
    ),
    Profile.FINANCIAL: (
        f.REVENUE,
        f.NET_INTEREST_INCOME,
        f.NET_INCOME,
        f.EQUITY,
        f.TOTAL_ASSETS,
        f.DIVIDENDS_PAID,
    ),
}
RATIOS = {
    Profile.INDUSTRIAL: (
        REVENUE_GROWTH,
        EBITDA_MARGIN,
        EBIT_MARGIN,
        NET_MARGIN,
        NET_DEBT_TO_EBITDA,
        FCF_CONVERSION,
        CAPEX_TO_REVENUE,
        ROE,
        EPS,
        PAYOUT,
    ),
    Profile.FINANCIAL: (REVENUE_GROWTH, NET_MARGIN, ROE, EQUITY_TO_ASSETS, EPS, PAYOUT),
}
# Montré à l'écran comme « non applicable » pour une financière
NOT_APPLICABLE = {
    Profile.INDUSTRIAL: (),
    Profile.FINANCIAL: (
        f.EBITDA,
        f.NET_DEBT,
        f.FREE_CASH_FLOW,
        EBITDA_MARGIN,
        NET_DEBT_TO_EBITDA,
        FCF_CONVERSION,
        CAPEX_TO_REVENUE,
    ),
}


def profile_of(industry: str | None) -> Profile:
    """Banques et assurances (industries Yahoo « Banks - … », « Insurance - … »).

    Les courtiers en assurance (« Insurance Brokers ») restent industriels : ils n'ont pas de
    bilan d'assureur et leur EBITDA a un sens.
    """
    text = (industry or "").lower()
    if text.startswith("banks"):
        return Profile.FINANCIAL
    if text.startswith("insurance") and "broker" not in text:
        return Profile.FINANCIAL
    return Profile.INDUSTRIAL


def year_label(period_end: date) -> str:
    """« 2025 » pour une clôture en décembre ; « 2025/26 » pour un exercice décalé (mars 2026).

    Une clôture en janvier (Nvidia : fin janvier 2026) est rattachée à l'année précédente.
    """
    if period_end.month == 12:
        return str(period_end.year)
    if period_end.month == 1:
        return str(period_end.year - 1)
    return f"{period_end.year - 1}/{period_end.year % 100:02d}"


def _ratio(num: float | None, den: float | None) -> float | None:
    if num is None or den is None or den <= 0:
        return None
    return num / den


def _consecutive(a: date, b: date) -> bool:
    return 300 <= (b - a).days <= 430


def leverage(net_debt: float | None, ebitda: float | None) -> Leverage | None:
    if net_debt is None:
        return None
    if net_debt < 0:
        return Leverage.NET_CASH
    if ebitda is None or ebitda <= 0:
        return None
    x = net_debt / ebitda
    if x < LEVERAGE_LOW:
        return Leverage.LOW
    if x <= LEVERAGE_HIGH:
        return Leverage.MODERATE
    return Leverage.HIGH


def ratios(years: list[FiscalYear]) -> dict[str, list[float | None]]:
    """Tous les ratios, une valeur par exercice (même ordre que `years`)."""
    out: dict[str, list[float | None]] = {
        k: []
        for k in (
            REVENUE_GROWTH,
            EBITDA_MARGIN,
            EBIT_MARGIN,
            NET_MARGIN,
            NET_DEBT_TO_EBITDA,
            FCF_CONVERSION,
            CAPEX_TO_REVENUE,
            ROE,
            EQUITY_TO_ASSETS,
            EPS,
            PAYOUT,
        )
    }
    for i, year in enumerate(years):
        v = year.values.get
        growth = None
        if i > 0 and _consecutive(years[i - 1].period_end, year.period_end):
            previous = years[i - 1].values.get(f.REVENUE)
            if v(f.REVENUE) is not None and previous is not None and previous > 0:
                growth = v(f.REVENUE) / previous - 1
        out[REVENUE_GROWTH].append(growth)
        out[EBITDA_MARGIN].append(_ratio(v(f.EBITDA), v(f.REVENUE)))
        out[EBIT_MARGIN].append(_ratio(v(f.EBIT), v(f.REVENUE)))
        out[NET_MARGIN].append(_ratio(v(f.NET_INCOME), v(f.REVENUE)))
        # Levier négatif (trésorerie nette) gardé : il se lit avec `leverage`
        out[NET_DEBT_TO_EBITDA].append(_ratio(v(f.NET_DEBT), v(f.EBITDA)))
        out[FCF_CONVERSION].append(_ratio(v(f.FREE_CASH_FLOW), v(f.NET_INCOME)))
        out[CAPEX_TO_REVENUE].append(_ratio(v(f.CAPEX), v(f.REVENUE)))
        out[ROE].append(_ratio(v(f.NET_INCOME), v(f.EQUITY)))
        out[EQUITY_TO_ASSETS].append(_ratio(v(f.EQUITY), v(f.TOTAL_ASSETS)))
        # Un BPA négatif a un sens (perte par action) : seul le nombre d'actions doit être > 0
        out[EPS].append(_ratio(v(f.NET_INCOME), v(f.SHARES)))
        out[PAYOUT].append(_ratio(v(f.DIVIDENDS_PAID), v(f.NET_INCOME)))
    return out


@dataclass(frozen=True)
class Cagr:
    """Croissance annuelle moyenne du CA entre le premier et le dernier exercice connus."""

    value: float
    years: int  # nombre d'années couvertes (3 pour 4 exercices)
    first: date
    last: date


def revenue_cagr(years: list[FiscalYear]) -> Cagr | None:
    """(CA final / CA initial)^(1/n) - 1. None si moins de 2 exercices ou CA initial ≤ 0."""
    known = [(y.period_end, y.values[f.REVENUE]) for y in years if f.REVENUE in y.values]
    if len(known) < 2:
        return None
    (first, start), (last, end) = known[0], known[-1]
    n = round((last - first).days / 365.25)
    if n < 1 or start <= 0 or end < 0:
        return None
    return Cagr((end / start) ** (1 / n) - 1, n, first, last)
