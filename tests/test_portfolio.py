"""Service et routes du portefeuille valorisé, sur la base de test et le faux fournisseur."""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from price_fakes import NOW
from sqlmodel import Session

from stock_screener.api import create_app
from stock_screener.domain.performance import Period
from stock_screener.portfolio import service
from stock_screener.portfolio.service import SparkRange
from stock_screener.prices import service as prices


@pytest.fixture
def synced(engine, session, portfolio, provider):
    """Portefeuille du conftest (EL.PA détenue, une valeur sans ticker), cours chargés."""
    prices.sync_tracked(session, provider, now=NOW)
    return portfolio


def test_positions_are_valued_at_the_last_quote(session, synced):
    el_listing, _, orphan = synced
    view = service.portfolio(session, now=NOW)
    el = next(p for p in view.positions if p.ticker == "EL.PA")
    quote = prices.latest_quote(session, el_listing.id, NOW)

    assert el.price == quote.price  # même cours que l'en-tête et /api/quotes
    assert el.value_eur == pytest.approx(quote.price)  # 1 titre, en euros
    assert el.unrealized_eur == pytest.approx(quote.price - 100)  # coût : 100 €
    assert el.day_gain_eur == pytest.approx(quote.change)  # pas de transaction aujourd'hui
    assert el.day_return_pct == pytest.approx(quote.change_pct)
    assert el.has_price and not el.stale

    no_price = next(p for p in view.positions if p.instrument_id == orphan.id)
    assert not no_price.has_price and no_price.value_eur == 100  # compté à son coût
    assert no_price.unrealized_eur == 0

    assert [p.value_eur for p in view.positions] == sorted(
        (p.value_eur for p in view.positions), reverse=True
    )
    assert sum(p.weight for p in view.positions) == pytest.approx(1)
    summary = view.summary
    assert summary.positions == 2 and summary.missing_prices == 1
    assert summary.value_eur == pytest.approx(el.value_eur + 100)
    assert summary.unrealized_pct == pytest.approx(el.unrealized_eur / 100)  # positions cotées
    assert summary.day_gain_eur == pytest.approx(el.day_gain_eur)


def test_performance_curves_end_at_the_current_value(session, synced):
    value = service.portfolio(session, now=NOW).summary.value_eur
    for period in Period:
        perf = service.performance(session, period, now=NOW)
        assert perf.end_value_eur == pytest.approx(value), period
        intraday = period in (Period.DAY, Period.WEEK)
        assert all(isinstance(p.label, int if intraday else str) for p in perf.points), period
        labels = [p.label for p in perf.points]
        assert labels == sorted(labels) and len(set(labels)) == len(labels), period


def test_performance_of_a_subset(session, synced):
    el_listing, *_ = synced
    perf = service.performance(session, Period.MONTH, {el_listing.instrument_id}, now=NOW)
    whole = service.performance(session, Period.MONTH, now=NOW)
    assert perf.gain_eur == pytest.approx(whole.gain_eur)  # la valeur sans cours ne bouge pas
    assert perf.end_value_eur == pytest.approx(whole.end_value_eur - 100)


def test_sparklines(session, synced):
    el_listing, *_ = synced
    day = service.sparklines(session, SparkRange.DAY, now=NOW)
    month = service.sparklines(session, SparkRange.MONTH, now=NOW)
    assert set(day) == {el_listing.instrument_id}  # la valeur sans ticker n'a pas de courbe
    # dernière séance seulement : les fausses barres vont de 0:00 à 14:55 UTC le 4 décembre
    assert len(day[el_listing.instrument_id]) == 180
    assert 20 <= len(month[el_listing.instrument_id]) <= 24


# --- Routes ----------------------------------------------------------------------------


@pytest.fixture
def client(engine, synced):
    return TestClient(create_app(engine=engine, clock=lambda: NOW))


def test_portfolio_route(client):
    body = client.get("/api/portfolio").json()
    assert body["summary"]["positions"] == 2
    first = body["positions"][0]
    assert first["ticker"] == "EL.PA" and first["currency"] == "EUR"
    assert isinstance(first["quantity"], str)  # Decimal exact, comme ailleurs dans l'API


def test_performance_route(client, synced):
    el_listing, *_ = synced
    body = client.get("/api/portfolio/performance", params={"period": "3Y"}).json()
    assert body["period"] == "3Y" and body["points"][0]["time"] < body["points"][-1]["time"]
    assert {"time", "value_eur", "gain_eur", "return_pct"} <= set(body["points"][0])
    day = client.get(
        "/api/portfolio/performance",
        params={"period": "1D", "instrument_ids": str(el_listing.instrument_id)},
    ).json()
    assert isinstance(day["points"][0]["time"], int)
    assert client.get("/api/portfolio/performance", params={"period": "2Y"}).status_code == 422
    bad = client.get("/api/portfolio/performance", params={"instrument_ids": "1,x"})
    assert bad.status_code == 422


def test_sparklines_route(client, synced):
    el_listing, *_ = synced
    body = client.get("/api/portfolio/sparklines", params={"range": "month"}).json()
    assert list(body) == [str(el_listing.instrument_id)]


def test_empty_portfolio(engine):
    with Session(engine) as session:
        view = service.portfolio(session, now=NOW)
        assert view.positions == [] and view.summary.value_eur == 0
        perf = service.performance(session, Period.MONTH, now=NOW - timedelta(days=1))
        assert perf.gain_eur == 0
