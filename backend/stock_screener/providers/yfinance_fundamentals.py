"""`FundamentalsProvider` sur yfinance : compte de résultat, bilan et flux de trésorerie annuels.

Yahoo ne nomme pas toujours ses postes de la même façon selon la société (pour les valeurs
françaises, `TotalRevenue` et `EBITDA` manquent, mais `OperatingRevenue` et `NormalizedEBITDA`
sont là). Chaque poste a donc une liste de libellés essayés **année par année**, dans l'ordre.

Yahoo renvoie 5 colonnes, dont la plus ancienne est en pratique vide : 4 exercices utiles.
Voir docs/recherche.md.
"""

import logging
import math
import time
from collections.abc import Callable
from datetime import date

from stock_screener.providers import fundamentals as f
from stock_screener.providers.fundamentals import (
    FiscalYear,
    FundamentalsError,
    Statements,
)

log = logging.getLogger(__name__)

# Libellés Yahoo (format `get_*_stmt(pretty=False)`), par ordre de préférence.
LABELS: dict[str, tuple[str, ...]] = {
    f.REVENUE: ("TotalRevenue", "OperatingRevenue"),
    f.EBITDA: ("EBITDA", "NormalizedEBITDA"),
    f.EBIT: ("EBIT", "OperatingIncome"),
    f.NET_INCOME: ("NetIncomeCommonStockholders", "NetIncome"),
    f.OPERATING_CASH_FLOW: ("OperatingCashFlow",),
    f.CAPEX: ("CapitalExpenditure",),
    f.FREE_CASH_FLOW: ("FreeCashFlow",),
    f.TOTAL_DEBT: ("TotalDebt",),
    f.LEASES: ("CapitalLeaseObligations",),
    f.CASH: ("CashCashEquivalentsAndShortTermInvestments", "CashAndCashEquivalents"),
    f.NET_DEBT: ("NetDebt",),
    f.EQUITY: ("CommonStockEquity", "StockholdersEquity"),
    f.TOTAL_ASSETS: ("TotalAssets",),
    f.NET_INTEREST_INCOME: ("NetInterestIncome",),
    f.DIVIDENDS_PAID: ("CommonStockDividendPaid", "CashDividendsPaid"),
    f.SHARES: ("OrdinarySharesNumber", "ShareIssued"),
}

# Postes comptés en négatif par Yahoo (sorties de trésorerie) : on les garde en positif.
_OUTFLOWS = {f.CAPEX, f.DIVIDENDS_PAID}

# Un exercice n'est gardé que s'il a au moins un de ces postes (la 5e colonne est vide).
_CORE = (f.REVENUE, f.NET_INCOME)


class RawStatements:
    """Ce que renvoie yfinance : 3 tableaux (lignes = postes, colonnes = dates de clôture)
    et le dictionnaire `info` (devise des comptes, secteur, industrie)."""

    def __init__(self, income, balance, cashflow, info: dict):
        self.frames = (income, balance, cashflow)
        self.info = info


Loader = Callable[[str], RawStatements]


def _yf_load(ticker: str) -> RawStatements:
    import yfinance as yf  # import tardif : long à charger, inutile hors ligne

    tk = yf.Ticker(ticker)
    income = tk.get_income_stmt(freq="yearly")
    balance = tk.get_balance_sheet(freq="yearly")
    cashflow = tk.get_cashflow(freq="yearly")
    try:
        info = tk.info or {}
    except Exception:  # `info` est fragile chez Yahoo : les comptes suffisent
        log.warning("yfinance : info indisponible pour %s", ticker, exc_info=True)
        info = {}
    return RawStatements(income, balance, cashflow, info)


def _number(value) -> float | None:
    try:
        x = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(x) or math.isinf(x) else x


def _cell(frames, labels: tuple[str, ...], column) -> float | None:
    """Premier libellé renseigné pour cette colonne, dans l'un des 3 tableaux."""
    for label in labels:
        for frame in frames:
            if frame is None or frame.empty or label not in frame.index:
                continue
            if column not in frame.columns:
                continue
            x = _number(frame.at[label, column])
            if x is not None:
                return x
    return None


def _to_date(column) -> date:
    return column.date() if hasattr(column, "date") else date.fromisoformat(str(column)[:10])


def parse(raw: RawStatements) -> Statements:
    """Normalise les tableaux yfinance en exercices (testé sans réseau)."""
    frames = raw.frames
    columns = {}
    for frame in frames:
        if frame is None or frame.empty:
            continue
        for column in frame.columns:
            columns.setdefault(_to_date(column), []).append(column)

    years = []
    for period_end in sorted(columns):
        values: dict[str, float] = {}
        for metric, labels in LABELS.items():
            for column in columns[period_end]:
                x = _cell(frames, labels, column)
                if x is not None:
                    values[metric] = abs(x) if metric in _OUTFLOWS else x
                    break
        if not any(m in values for m in _CORE):
            continue
        estimated = set()
        if f.FREE_CASH_FLOW not in values and {f.OPERATING_CASH_FLOW, f.CAPEX} <= values.keys():
            values[f.FREE_CASH_FLOW] = values[f.OPERATING_CASH_FLOW] - values[f.CAPEX]
            estimated.add(f.FREE_CASH_FLOW)
        if f.NET_DEBT not in values and {f.TOTAL_DEBT, f.CASH} <= values.keys():
            # Même définition que Yahoo : dette brute hors loyers, moins la trésorerie
            values[f.NET_DEBT] = values[f.TOTAL_DEBT] - values.get(f.LEASES, 0.0) - values[f.CASH]
            estimated.add(f.NET_DEBT)
        years.append(FiscalYear(period_end, values, frozenset(estimated)))

    info = raw.info or {}
    return Statements(
        currency=info.get("financialCurrency") or info.get("currency"),
        sector=info.get("sector"),
        industry=info.get("industry"),
        years=years,
    )


class YFinanceFundamentals:
    name = "yfinance"

    def __init__(
        self,
        load: Loader = _yf_load,
        retries: int = 1,
        backoff: float = 2.0,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self._load = load
        self._retries = retries
        self._backoff = backoff
        self._sleep = sleep

    def annual(self, ticker: str) -> Statements:
        for attempt in range(self._retries + 1):
            try:
                raw = self._load(ticker)
                break
            except Exception as exc:  # yfinance lève des exceptions variées
                log.warning("yfinance : comptes de %s en échec (%s)", ticker, exc)
                if attempt == self._retries:
                    raise FundamentalsError(f"Yahoo injoignable : {exc}") from exc
                self._sleep(self._backoff * (attempt + 1))
        return parse(raw)
