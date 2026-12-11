"""Valorisation : multiples par exercice et au dernier cours (domain/multiples.py, service)."""

from datetime import date, timedelta

import pytest
from price_fakes import NOW, add_instrument, bar
from sqlmodel import Session

from stock_screener.db.models import FxBar, PriceBar
from stock_screener.domain import multiples as m
from stock_screener.domain.bars import session_ts
from stock_screener.domain.enums import BarInterval
from stock_screener.providers.fundamentals import FiscalYear, Statements
from stock_screener.research import service

Y24, Y25 = date(2024, 12, 31), date(2025, 12, 31)


def year(day: date, **values) -> FiscalYear:
    return FiscalYear(day, values)


def industrial() -> list[FiscalYear]:
    common = dict(ebitda=200.0, net_debt=300.0, equity=1000.0, shares=10.0)
    return [
        year(Y24, net_income=80.0, free_cash_flow=40.0, dividends_paid=20.0, **common),
        year(Y25, net_income=100.0, free_cash_flow=60.0, dividends_paid=30.0, **common),
    ]


# --- Fonctions pures -------------------------------------------------------------------


def test_value_at_takes_last_known_close_within_the_gap():
    series = [(date(2025, 12, 29), 10.0), (date(2025, 12, 30), 11.0), (date(2026, 1, 2), 12.0)]
    assert m.value_at(series, Y25) == 11.0  # 31 décembre férié : la veille
    assert m.value_at(series, date(2025, 12, 1)) is None  # rien avant
    assert m.value_at(series, date(2026, 2, 1)) is None  # dernière clôture trop ancienne
    assert m.value_at(series, date(2026, 2, 1), timedelta(days=60)) == 12.0


def test_multiples_by_year_and_current():
    out = m.multiples(industrial(), [80.0, 120.0], 150.0)
    assert out.by_year[m.MARKET_CAP] == [800.0, 1200.0]
    assert out.by_year[m.ENTERPRISE_VALUE] == [1100.0, 1500.0]
    assert out.by_year[m.PER] == [10.0, 12.0]
    assert out.by_year[m.EV_TO_EBITDA] == [5.5, 7.5]
    assert out.by_year[m.FCF_YIELD] == [0.05, 0.05]
    assert out.by_year[m.PRICE_TO_BOOK] == [0.8, 1.2]
    assert out.by_year[m.DIVIDEND_YIELD] == [0.025, 0.025]
    # Au dernier cours, avec les comptes du dernier exercice
    assert out.current[m.MARKET_CAP] == 1500.0 and out.current[m.PER] == 15.0
    assert out.current[m.EV_TO_EBITDA] == 9.0


def test_not_significant_cases():
    years = [
        year(
            Y25,
            net_income=-10.0,
            ebitda=-5.0,
            equity=-1.0,
            net_debt=0.0,
            free_cash_flow=-20.0,
            shares=10.0,
        )
    ]
    out = m.multiples(years, [10.0], None)
    assert out.by_year[m.PER] == [None]  # perte
    assert out.by_year[m.EV_TO_EBITDA] == [None]
    assert out.by_year[m.PRICE_TO_BOOK] == [None]
    assert out.by_year[m.FCF_YIELD] == [pytest.approx(-0.2)]  # rendement négatif gardé
    assert all(v is None for v in out.current.values())  # pas de cours
    # Exercice sans cours (historique trop court) ou sans nombre d'actions
    out = m.multiples([year(Y25, net_income=1.0)], [None], 10.0)
    assert out.by_year[m.MARKET_CAP] == [None] and out.current[m.PER] is None


def test_split_uses_latest_share_count():
    # Division par 10 en 2025 : Yahoo a ajusté les cours de 2024, pas les actions des comptes
    years = [year(Y24, net_income=100.0, shares=10.0), year(Y25, net_income=100.0, shares=100.0)]
    assert m.shares_basis(years) == [100.0, 100.0]
    assert m.multiples(years, [10.0, 12.0], None).by_year[m.PER] == [10.0, 12.0]
    # Une augmentation de capital (+30 %) n'est pas une division
    years = [year(Y24, shares=10.0), year(Y25, shares=13.0)]
    assert m.shares_basis(years) == [10.0, 13.0]


def test_convert_currencies():
    rates = {"USD": 1.10, "GBP": 0.85}
    rate = rates.get
    assert m.convert(100.0, "EUR", "EUR", rate) == 100.0
    assert m.convert(100.0, "EUR", "USD", rate) == pytest.approx(110.0)
    assert m.convert(110.0, "USD", "EUR", rate) == pytest.approx(100.0)
    assert m.convert(850.0, "GBp", "GBP", rate) == pytest.approx(8.5)  # pence → livres
    assert m.convert(100.0, "EUR", "JPY", rate) is None  # taux inconnu
    assert m.convert(100.0, "EUR", None, rate) == 100.0


# --- Service ---------------------------------------------------------------------------


class Fake:
    name = "fake"

    def __init__(self, statements: Statements):
        self.statements = statements

    def annual(self, ticker):
        return self.statements


def add_closes(session: Session, listing_id: int, closes: dict[date, float]) -> None:
    for day, close in closes.items():
        b = bar(session_ts(day), close)
        session.add(
            PriceBar(
                listing_id=listing_id,
                interval=BarInterval.D1,
                ts=b.ts,
                open=b.open,
                high=b.high,
                low=b.low,
                close=b.close,
                volume=b.volume,
            )
        )
    session.commit()


def test_service_adds_valuation(session):
    instrument, listing = add_instrument(session, "SOITEC", "SOI.PA")
    add_closes(session, listing.id, {Y24: 80.0, Y25: 120.0, NOW.date(): 150.0})
    out = service.fundamentals(
        session, Fake(Statements("EUR", None, None, industrial())), instrument.id, NOW
    )
    rows = {r.key: r.values for r in out.valuation}
    assert rows[m.PER] == [10.0, 12.0]
    assert out.valuation_current[m.PER] == 15.0
    assert out.market.price == 150.0 and not out.market.converted and out.market.note is None


def test_service_converts_with_fx_and_explains_missing_rate(session):
    # Cotée en euros, comptes en dollars
    instrument, listing = add_instrument(session, "STMICRO", "STMPA.PA")
    add_closes(session, listing.id, {Y25: 100.0, NOW.date(): 100.0})
    st = Statements("USD", None, None, [year(Y25, net_income=110.0, shares=10.0)])
    out = service.fundamentals(session, Fake(st), instrument.id, NOW)
    assert out.market.converted and out.valuation_current[m.PER] is None
    assert "EUR/USD" in out.market.note

    for day in (Y25, NOW.date()):
        session.add(FxBar(currency="USD", interval=BarInterval.D1, ts=session_ts(day), close=1.1))
    session.commit()
    out = service.fundamentals(session, Fake(st), instrument.id, NOW)
    # 100 € = 110 $ par action, 10 actions, résultat net 110 $ : PER 10
    assert out.valuation_current[m.PER] == pytest.approx(10.0)
    assert {r.key: r.values for r in out.valuation}[m.PER] == [pytest.approx(10.0)]
    assert out.market.note is None


def test_service_bank_valuation_rows(session):
    instrument, listing = add_instrument(session, "BNP", "BNP.PA")
    add_closes(session, listing.id, {NOW.date(): 60.0})
    bank = Statements(
        "EUR",
        "Financial Services",
        "Banks - Diversified",
        [year(Y25, net_income=10.0, equity=100.0, shares=1.0)],
    )
    out = service.fundamentals(session, Fake(bank), instrument.id, NOW)
    assert [r.key for r in out.valuation] == list(m.ROWS[m.Profile.FINANCIAL])
    assert m.EV_TO_EBITDA in out.not_applicable
    assert out.valuation_current[m.PRICE_TO_BOOK] == pytest.approx(0.6)


def test_service_without_prices(session):
    instrument, _ = add_instrument(session, "SANS COURS", "XX.PA")
    out = service.fundamentals(
        session, Fake(Statements("EUR", None, None, industrial())), instrument.id, NOW
    )
    assert out.market is None and all(v is None for v in out.valuation_current.values())


def test_price_sync_fetches_the_accounts_currency_rate(session):
    from price_fakes import FakeProvider, daily_series

    from stock_screener.db.models import FundamentalsFetch
    from stock_screener.prices import service as prices

    instrument, listing = add_instrument(session, "STMICRO", "STMPA.PA")
    session.add(
        FundamentalsFetch(
            instrument_id=instrument.id,
            ticker="STMPA.PA",
            source="fake",
            currency="USD",
            attempted_at=NOW,
        )
    )
    session.commit()
    provider = FakeProvider()
    for ticker in ("STMPA.PA", "EURUSD=X"):
        provider.data[(ticker, BarInterval.D1)] = daily_series(30, NOW.date())
    prices.sync_listings(session, provider, [listing], NOW)
    assert "EURUSD=X" in provider.starts(BarInterval.D1)
