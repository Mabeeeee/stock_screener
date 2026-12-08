"""Recherche avancée : lecture des comptes yfinance, indicateurs, cache, routes."""

from datetime import date, timedelta

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from price_fakes import NOW, add_instrument

from stock_screener.api import create_app
from stock_screener.db.models import FundamentalsFetch, FundamentalValue
from stock_screener.domain import fundamentals as d
from stock_screener.providers import fundamentals as f
from stock_screener.providers.fundamentals import FiscalYear, FundamentalsError, Statements
from stock_screener.providers.yfinance_fundamentals import (
    RawStatements,
    YFinanceFundamentals,
    parse,
)
from stock_screener.research import service
from stock_screener.research.service import MAX_AGE, RETRY_AFTER, UnknownInstrumentError

NAN = float("nan")
COLS = [pd.Timestamp("2025-12-31"), pd.Timestamp("2024-12-31"), pd.Timestamp("2021-12-31")]


def frame(rows: dict[str, list[float]]) -> pd.DataFrame:
    return pd.DataFrame(rows, index=COLS).T


def raw(info=None) -> RawStatements:
    """Comme Yahoo pour une valeur française : OperatingRevenue, NormalizedEBITDA, 3e colonne
    vide."""
    income = frame(
        {
            "OperatingRevenue": [1000.0, 800.0, NAN],
            "NormalizedEBITDA": [200.0, 150.0, NAN],
            "EBIT": [150.0, 100.0, NAN],
            "NetIncome": [110.0, 90.0, NAN],
            "NetIncomeCommonStockholders": [100.0, NAN, NAN],
        }
    )
    balance = frame(
        {
            "TotalDebt": [500.0, 400.0, NAN],
            "CapitalLeaseObligations": [100.0, 100.0, NAN],
            "CashAndCashEquivalents": [100.0, 120.0, NAN],
            "NetDebt": [NAN, 180.0, NAN],
            "CommonStockEquity": [1000.0, 900.0, NAN],
            "OrdinarySharesNumber": [50.0, 50.0, NAN],
        }
    )
    cashflow = frame(
        {
            "OperatingCashFlow": [180.0, 140.0, NAN],
            "CapitalExpenditure": [-60.0, -50.0, NAN],
            "FreeCashFlow": [NAN, 90.0, NAN],
            "CommonStockDividendPaid": [NAN, -40.0, NAN],
            "CashDividendsPaid": [-45.0, -40.0, NAN],
        }
    )
    info = {"financialCurrency": "EUR", "sector": "Technology", "industry": "Software"} | (
        info or {}
    )
    return RawStatements(income, balance, cashflow, info)


# --- Lecture des tableaux yfinance -----------------------------------------------------


def test_parse_uses_fallback_labels_year_by_year():
    st = parse(raw())
    assert st.currency == "EUR" and st.industry == "Software"
    assert [y.period_end for y in st.years] == [date(2024, 12, 31), date(2025, 12, 31)]
    old, new = st.years
    assert new.values[f.REVENUE] == 1000 and new.values[f.EBITDA] == 200
    # Part du groupe quand elle est là, sinon le résultat net total
    assert new.values[f.NET_INCOME] == 100 and old.values[f.NET_INCOME] == 90
    # Sorties de trésorerie en positif ; libellé de secours pour 2025
    assert new.values[f.CAPEX] == 60 and new.values[f.DIVIDENDS_PAID] == 45


def test_parse_estimates_missing_net_debt_and_free_cash_flow():
    old, new = parse(raw()).years
    assert old.values[f.NET_DEBT] == 180 and old.estimated == frozenset()
    # 500 de dette brute - 100 de loyers - 100 de trésorerie
    assert new.values[f.NET_DEBT] == 300
    assert new.values[f.FREE_CASH_FLOW] == 120  # 180 - 60
    assert new.estimated == {f.NET_DEBT, f.FREE_CASH_FLOW}


def test_parse_without_data():
    empty = pd.DataFrame()
    st = parse(RawStatements(empty, empty, empty, {}))
    assert st.years == [] and st.currency is None


def test_provider_retries_then_raises():
    sleeps = []

    def boom(ticker):
        raise ConnectionError("hors ligne")

    provider = YFinanceFundamentals(load=boom, retries=1, sleep=sleeps.append)
    with pytest.raises(FundamentalsError, match="hors ligne"):
        provider.annual("SOI.PA")
    assert sleeps == [2.0]


# --- Indicateurs -----------------------------------------------------------------------


def year(day: date, **values) -> FiscalYear:
    return FiscalYear(day, values)


def test_ratios():
    years = parse(raw()).years
    r = d.ratios(years)
    assert r[d.REVENUE_GROWTH] == [None, pytest.approx(0.25)]
    assert r[d.EBITDA_MARGIN] == [pytest.approx(0.1875), pytest.approx(0.2)]
    assert r[d.EBIT_MARGIN][1] == pytest.approx(0.15)
    assert r[d.NET_MARGIN][1] == pytest.approx(0.1)
    assert r[d.NET_DEBT_TO_EBITDA] == [pytest.approx(1.2), pytest.approx(1.5)]
    assert r[d.FCF_CONVERSION][1] == pytest.approx(1.2)
    assert r[d.CAPEX_TO_REVENUE][1] == pytest.approx(0.06)
    assert r[d.ROE][1] == pytest.approx(0.1)
    assert r[d.EPS][1] == pytest.approx(2.0)
    assert r[d.PAYOUT][1] == pytest.approx(0.45)
    assert r[d.EQUITY_TO_ASSETS] == [None, None]  # pas de total de bilan


def test_ratios_edge_cases():
    loss = year(date(2025, 3, 31), revenue=0.0, net_income=-10.0, shares=5.0, ebitda=-1.0)
    r = d.ratios([loss])
    assert r[d.NET_MARGIN] == [None]  # CA nul
    assert r[d.EPS] == [-2.0]  # perte par action : gardée
    assert r[d.FCF_CONVERSION] == [None] and r[d.PAYOUT] == [None]  # RN négatif


def test_growth_needs_consecutive_years():
    years = [year(date(2022, 12, 31), revenue=100.0), year(date(2024, 12, 31), revenue=150.0)]
    assert d.ratios(years)[d.REVENUE_GROWTH] == [None, None]


def test_revenue_cagr():
    years = [
        year(date(2022, 12, 31), revenue=100.0),
        year(date(2023, 12, 31)),
        year(date(2025, 12, 31), revenue=133.1),
    ]
    cagr = d.revenue_cagr(years)
    assert cagr.years == 3 and cagr.value == pytest.approx(0.1)
    assert d.revenue_cagr(years[:1]) is None
    assert d.revenue_cagr([year(date(2024, 12, 31), revenue=-1.0), years[2]]) is None


def test_leverage():
    assert d.leverage(-5.0, None) is d.Leverage.NET_CASH
    assert d.leverage(100.0, 60.0) is d.Leverage.LOW
    assert d.leverage(100.0, 50.0) is d.Leverage.MODERATE  # 2,0 : déjà « modéré »
    assert d.leverage(350.0, 100.0) is d.Leverage.MODERATE
    assert d.leverage(400.0, 100.0) is d.Leverage.HIGH
    assert d.leverage(100.0, -5.0) is None and d.leverage(None, 10.0) is None


def test_profile_and_labels():
    assert d.profile_of("Banks - Regional") is d.Profile.FINANCIAL
    assert d.profile_of("Insurance - Diversified") is d.Profile.FINANCIAL
    assert d.profile_of("Insurance Brokers") is d.Profile.INDUSTRIAL
    assert d.profile_of(None) is d.Profile.INDUSTRIAL
    assert d.year_label(date(2025, 12, 31)) == "2025"
    assert d.year_label(date(2026, 3, 31)) == "2025/26"
    assert d.year_label(date(2026, 1, 25)) == "2025"


# --- Cache et service ------------------------------------------------------------------


class FakeFundamentals:
    name = "fake"

    def __init__(self, statements: Statements | None = None):
        self.statements = statements or parse(raw())
        self.error: str | None = None
        self.calls: list[str] = []

    def annual(self, ticker):
        self.calls.append(ticker)
        if self.error:
            raise FundamentalsError(self.error)
        return self.statements


@pytest.fixture
def soitec(session):
    instrument, _ = add_instrument(session, "SOITEC", "SOI.PA")
    session.commit()
    return instrument.id


def test_first_open_fetches_and_caches(session, soitec):
    provider = FakeFundamentals()
    out = service.fundamentals(session, provider, soitec, NOW)
    assert out.status == "ok" and out.profile is d.Profile.INDUSTRIAL
    assert [y.label for y in out.years] == ["2024", "2025"]
    revenue = next(r for r in out.amounts if r.key == f.REVENUE)
    assert revenue.values == [800, 1000]
    net_debt = next(r for r in out.amounts if r.key == f.NET_DEBT)
    assert net_debt.estimated == [False, True]
    assert out.leverage == [d.Leverage.LOW, d.Leverage.LOW]
    assert out.revenue_cagr.value == pytest.approx(0.25) and out.revenue_cagr.first == "2024"
    assert out.source == "fake" and out.fetched_at == NOW and out.not_applicable == []
    # Relu depuis la base, sans nouvel appel, tant que le cache a moins de 7 jours
    again = service.fundamentals(session, provider, soitec, NOW + MAX_AGE - timedelta(seconds=1))
    assert again.amounts == out.amounts and provider.calls == ["SOI.PA"]
    service.fundamentals(session, provider, soitec, NOW + MAX_AGE)
    assert provider.calls == ["SOI.PA", "SOI.PA"]


def test_failure_keeps_the_cache_and_waits_before_retrying(session, soitec):
    provider = FakeFundamentals()
    service.fundamentals(session, provider, soitec, NOW)
    provider.error = "Yahoo injoignable"
    later = NOW + MAX_AGE
    out = service.fundamentals(session, provider, soitec, later)
    assert out.status == "ok" and out.error == "Yahoo injoignable" and out.fetched_at == NOW
    assert len(out.years) == 2
    service.fundamentals(session, provider, soitec, later + RETRY_AFTER - timedelta(seconds=1))
    assert len(provider.calls) == 2  # pas de nouvelle tentative avant 15 min
    provider.error = None
    out = service.fundamentals(session, provider, soitec, later + RETRY_AFTER)
    assert out.error is None and out.fetched_at == later + RETRY_AFTER


def test_never_fetched_and_offline(session, soitec):
    provider = FakeFundamentals()
    provider.error = "Yahoo injoignable"
    out = service.fundamentals(session, provider, soitec, NOW)
    assert out.status == "unavailable" and out.years == [] and out.error


def test_force_refresh_replaces_values(session, soitec):
    provider = FakeFundamentals()
    service.fundamentals(session, provider, soitec, NOW)
    provider.statements = Statements("EUR", None, None, [year(date(2025, 12, 31), revenue=5.0)])
    out = service.fundamentals(session, provider, soitec, NOW, force=True)
    assert [y.label for y in out.years] == ["2025"]
    assert len(session.exec(FundamentalValue.__table__.select()).all()) == 1


def test_bank_profile(session, soitec):
    bank = Statements(
        "EUR",
        "Financial Services",
        "Banks - Diversified",
        [year(date(2025, 12, 31), revenue=50.0, net_income=10.0, equity=100.0, total_assets=2e3)],
    )
    out = service.fundamentals(session, FakeFundamentals(bank), soitec, NOW)
    assert out.profile is d.Profile.FINANCIAL
    assert [r.key for r in out.amounts] == list(d.AMOUNTS[d.Profile.FINANCIAL])
    assert f.EBITDA in out.not_applicable and d.NET_DEBT_TO_EBITDA in out.not_applicable
    ratios = {r.key: r.values for r in out.ratios}
    assert ratios[d.ROE] == [pytest.approx(0.1)]
    assert ratios[d.EQUITY_TO_ASSETS] == [pytest.approx(0.05)]
    assert out.leverage == [None]


def test_no_ticker_and_empty(session, soitec):
    orphan, _ = add_instrument(session, "SANS TICKER", None)
    session.commit()
    provider = FakeFundamentals(Statements(None, None, None, []))
    assert service.fundamentals(session, provider, orphan.id, NOW).status == "no_ticker"
    assert service.fundamentals(session, provider, soitec, NOW).status == "empty"
    assert provider.calls == ["SOI.PA"]
    with pytest.raises(UnknownInstrumentError):
        service.fundamentals(session, provider, 999, NOW)


def test_cache_follows_the_ticker(session, soitec):
    provider = FakeFundamentals()
    service.fundamentals(session, provider, soitec, NOW)
    fetch = session.get(FundamentalsFetch, soitec)
    fetch.ticker = "AUTRE.PA"  # la cotation de référence a changé depuis
    session.commit()
    service.fundamentals(session, provider, soitec, NOW + timedelta(minutes=1))
    assert provider.calls == ["SOI.PA", "SOI.PA"]


# --- Routes ----------------------------------------------------------------------------


def test_routes(engine, session, soitec):
    provider = FakeFundamentals()
    http = TestClient(create_app(engine=engine, fundamentals_provider=provider, clock=lambda: NOW))
    body = http.get(f"/api/research/instruments/{soitec}/fundamentals").json()
    assert body["status"] == "ok" and body["profile"] == "industrial"
    assert body["years"][0] == {"period_end": "2024-12-31", "label": "2024"}
    assert body["leverage"] == ["low", "low"]
    assert body["revenue_cagr"]["years"] == 1
    http.get(f"/api/research/instruments/{soitec}/fundamentals")
    assert len(provider.calls) == 1
    http.post(f"/api/research/instruments/{soitec}/fundamentals/refresh")
    assert len(provider.calls) == 2
    assert http.get("/api/research/instruments/999/fundamentals").status_code == 404
    assert http.post("/api/research/instruments/999/fundamentals/refresh").status_code == 404


# --- Vrais services (make test-network) ------------------------------------------------


@pytest.mark.network
def test_yahoo_still_gives_annual_statements():
    st = YFinanceFundamentals().annual("MC.PA")
    assert st.currency == "EUR" and len(st.years) >= 3
    last = st.years[-1].values
    for metric in (f.REVENUE, f.EBITDA, f.NET_INCOME, f.NET_DEBT, f.FREE_CASH_FLOW):
        assert metric in last, metric
