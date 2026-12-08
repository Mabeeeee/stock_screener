"""Interface `FundamentalsProvider` : comptes annuels d'une société (Recherche avancée).

Une seule méthode, `annual`, pour rester facile à remplacer (FMP, EODHD, ESEF…) et à simuler
en test. Le fournisseur renvoie des montants **bruts**, dans la devise des comptes ; les
indicateurs (marges, ratios, croissances) sont calculés par `domain/fundamentals.py`.

Voir docs/recherche.md.
"""

from dataclasses import dataclass, field
from datetime import date
from typing import Protocol

# Postes demandés au fournisseur (clés stockées en base : ne pas les renommer sans migration).
REVENUE = "revenue"  # chiffre d'affaires (produit net bancaire / primes pour les financières)
EBITDA = "ebitda"
EBIT = "ebit"  # résultat opérationnel
NET_INCOME = "net_income"  # résultat net part du groupe
OPERATING_CASH_FLOW = "operating_cash_flow"
CAPEX = "capex"  # investissements, en positif
FREE_CASH_FLOW = "free_cash_flow"
TOTAL_DEBT = "total_debt"  # dette financière brute, loyers (IFRS 16) compris
LEASES = "leases"  # dettes de loyers (IFRS 16)
CASH = "cash"  # trésorerie et équivalents
NET_DEBT = "net_debt"  # dette nette hors loyers ; négative = trésorerie nette
EQUITY = "equity"  # capitaux propres part du groupe
TOTAL_ASSETS = "total_assets"
NET_INTEREST_INCOME = "net_interest_income"  # marge nette d'intérêts (banques)
DIVIDENDS_PAID = "dividends_paid"  # dividendes versés aux actionnaires, en positif
SHARES = "shares"  # nombre d'actions en circulation (hors autodétention)

METRICS = (
    REVENUE,
    EBITDA,
    EBIT,
    NET_INCOME,
    OPERATING_CASH_FLOW,
    CAPEX,
    FREE_CASH_FLOW,
    TOTAL_DEBT,
    LEASES,
    CASH,
    NET_DEBT,
    EQUITY,
    TOTAL_ASSETS,
    NET_INTEREST_INCOME,
    DIVIDENDS_PAID,
    SHARES,
)


@dataclass(frozen=True)
class FiscalYear:
    """Un exercice : date de clôture et postes connus (un poste absent n'est pas dans `values`)."""

    period_end: date
    values: dict[str, float]
    # Postes recalculés faute d'être fournis tels quels (ex. dette nette), pour le signaler
    estimated: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Statements:
    """Comptes annuels d'une société, du plus ancien au plus récent exercice."""

    currency: str | None  # devise des comptes (peut différer de celle de cotation)
    sector: str | None  # secteur et industrie selon la source (ex. « Banks - Regional »)
    industry: str | None
    years: list[FiscalYear] = field(default_factory=list)


class FundamentalsError(RuntimeError):
    """La source n'a pas répondu (réseau, limitation…). Pas d'erreur pour « aucune donnée »."""


class FundamentalsProvider(Protocol):
    name: str

    def annual(self, ticker: str) -> Statements:
        """Exercices annuels disponibles (vide si la source n'a rien pour ce ticker).

        Lève `FundamentalsError` si la source est injoignable.
        """
        ...
