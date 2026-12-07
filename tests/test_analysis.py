"""Analyse : barre latérale (Mon portefeuille, Consultées récemment), routes.

Base du conftest : EL.PA détenue, NVDA dans une poche sans être détenue, une valeur détenue
sans ticker, OR.PA ni détenue ni suivie (aucun cours).
"""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from price_fakes import NOW, add_instrument
from sqlmodel import select

from stock_screener.analysis import service
from stock_screener.analysis.service import RECENT_LIMIT, UnknownInstrumentError
from stock_screener.api import create_app
from stock_screener.db.models import Instrument, RecentView
from stock_screener.prices import service as prices


@pytest.fixture
def synced(session, portfolio, provider):
    prices.sync_tracked(session, provider, now=NOW)
    el_listing, nvda_listing, orphan = portfolio
    other = session.exec(select(Instrument).where(Instrument.name == "NON SUIVIE")).one()
    return el_listing.instrument_id, nvda_listing.instrument_id, orphan.id, other.id


def test_portfolio_lists_open_positions_with_quotes(session, synced):
    el, _, orphan, _ = synced
    bar = service.sidebar(session, NOW)
    assert {line.instrument_id for line in bar.portfolio} == {el, orphan}
    line = next(line for line in bar.portfolio if line.instrument_id == el)
    assert line.held and line.ticker == "EL.PA" and line.price is not None
    no_ticker = next(line for line in bar.portfolio if line.instrument_id == orphan)
    assert no_ticker.price is None and no_ticker.day_change_pct is None
    assert bar.recent == []


def test_recent_most_recent_first_without_duplicates(session, synced):
    el, nvda, _, other = synced
    service.record_view(session, el, NOW)
    service.record_view(session, other, NOW + timedelta(minutes=1))
    service.record_view(session, nvda, NOW + timedelta(minutes=2))
    service.record_view(session, el, NOW + timedelta(minutes=3))
    recent = service.sidebar(session, NOW).recent
    assert [line.instrument_id for line in recent] == [el, nvda, other]
    assert [line.held for line in recent] == [True, False, False]
    assert recent[2].price is None  # jamais synchronisée : pas de cours


def test_recent_is_bounded(session, synced):
    ids = [add_instrument(session, f"VALEUR {i}", f"V{i}.PA")[0].id for i in range(15)]
    session.commit()
    for i, iid in enumerate(ids):
        service.record_view(session, iid, NOW + timedelta(minutes=i))
    assert service.recent_ids(session) == ids[::-1][:RECENT_LIMIT]
    assert len(session.exec(select(RecentView)).all()) == RECENT_LIMIT


def test_unknown_value_and_clear(session, synced):
    with pytest.raises(UnknownInstrumentError):
        service.record_view(session, 999, NOW)
    service.record_view(session, synced[0], NOW)
    service.clear_recent(session)
    assert service.recent_ids(session) == []


def test_routes(engine, synced):
    el, nvda, _, _ = synced
    http = TestClient(create_app(engine=engine, clock=lambda: NOW))
    assert http.post("/api/analysis/recent", json={"instrument_id": nvda}).status_code == 204
    assert http.post("/api/analysis/recent", json={"instrument_id": 999}).status_code == 404
    body = http.get("/api/analysis/sidebar").json()
    assert el in [line["instrument_id"] for line in body["portfolio"]]
    assert [line["instrument_id"] for line in body["recent"]] == [nvda]
    assert {"name", "ticker", "currency", "price", "day_change_pct", "stale", "held"} <= set(
        body["recent"][0]
    )
    hit = http.get(f"/api/instruments/{nvda}").json()
    assert hit["name"] == "NVIDIA" and hit["ticker"] == "NVDA"
    assert http.get("/api/instruments/999").status_code == 404
    assert http.delete("/api/analysis/recent").status_code == 204
    assert http.get("/api/analysis/sidebar").json()["recent"] == []
