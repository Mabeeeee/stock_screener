"""Analyse : barre latérale (Mon portefeuille, Consultées récemment), routes.

Base du conftest : EL.PA détenue, NVDA dans une poche sans être détenue, une valeur détenue
sans ticker, OR.PA ni détenue ni suivie (aucun cours).
"""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal as D

import pytest
from fastapi.testclient import TestClient
from price_fakes import NOW, add_instrument, bar
from sqlmodel import select

from stock_screener.analysis import service
from stock_screener.analysis.service import RECENT_LIMIT, UnknownInstrumentError
from stock_screener.api import create_app
from stock_screener.db.models import Instrument, RecentView
from stock_screener.domain.bars import Bar, session_ts
from stock_screener.domain.market import market_stats, months_before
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


# --- Valeurs consultées : suivies par le rafraîchissement ------------------------------


def test_viewed_value_is_tracked(session, synced):
    other = synced[3]
    assert other not in prices.tracked_instrument_ids(session)
    service.record_view(session, other, NOW)
    assert other in prices.tracked_instrument_ids(session)


class SpyRefresher:
    def __init__(self, failures=None):
        self.woken = 0
        self.failures = failures or {}

    def wake(self):
        self.woken += 1

    def state(self):
        return type("State", (), {"failures": self.failures})()


def test_opening_a_sheet_wakes_the_refresher(engine, synced):
    spy = SpyRefresher(failures={"OR.PA": "aucune donnée"})
    http = TestClient(create_app(engine=engine, clock=lambda: NOW, refresher=spy))
    other = synced[3]
    assert http.post("/api/analysis/recent", json={"instrument_id": other}).status_code == 204
    assert spy.woken == 1
    body = http.get(f"/api/analysis/instruments/{other}").json()
    assert body["sheet"]["quote"] is None and body["sheet"]["tracked"] is True
    assert body["price_error"] == "aucune donnée"


# --- Indicateurs de marché --------------------------------------------------------------


def day_bar(day: date, low: float, high: float, volume: int | None = 100) -> Bar:
    return Bar(session_ts(day), low + 1, high, low, high - 1, volume)


def test_months_before_clamps_to_the_end_of_the_month():
    assert months_before(date(2026, 5, 31), 3) == date(2026, 2, 28)
    assert months_before(date(2026, 1, 15), 3) == date(2025, 10, 15)


def test_market_stats_52_weeks_and_volume():
    today = date(2026, 12, 4)
    daily = [
        day_bar(date(2025, 12, 4), 1, 500),  # 52 semaines + 1 jour : hors fenêtre
        day_bar(date(2026, 3, 2), 50, 300),  # plus haut sur 52 semaines
        day_bar(date(2026, 6, 1), 20, 90),  # plus bas
        day_bar(date(2026, 9, 3), 60, 80, volume=1000),  # avant les 3 mois
        day_bar(date(2026, 11, 2), 70, 90, volume=200),
        day_bar(date(2026, 11, 3), 70, 90, volume=None),  # ignorée
        day_bar(date(2026, 12, 4), 75, 95, volume=400),
    ]
    stats = market_stats(daily, [], date(2026, 12, 4), today)
    assert (stats.high_52w.price, stats.high_52w.day) == (300, date(2026, 3, 2))
    assert (stats.low_52w.price, stats.low_52w.day) == (20, date(2026, 6, 1))
    assert stats.avg_volume_3m == 300 and stats.volume_sessions == 2
    assert (stats.session.low, stats.session.high, stats.session.volume) == (75, 95, 400)


def test_session_from_intraday_when_the_daily_bar_is_missing():
    monday = date(2026, 12, 7)
    start = datetime(2026, 12, 7, 8, 0, tzinfo=UTC)
    intraday = [bar(start + timedelta(minutes=5 * i), 100 + i, volume=10) for i in range(3)]
    stats = market_stats([day_bar(date(2026, 12, 4), 90, 99)], intraday, monday, monday)
    assert stats.session.open == 100 and stats.session.high == 103 and stats.session.low == 99
    assert stats.session.volume == 30


def test_empty_cache():
    stats = market_stats([], [], None, date(2026, 12, 4))
    assert stats.session is None and stats.high_52w is None and stats.avg_volume_3m is None


# --- Fiche ------------------------------------------------------------------------------


def test_sheet_of_a_held_value(session, synced):
    el = synced[0]
    sheet = service.sheet(session, el, NOW)
    assert sheet.ticker == "EL.PA" and sheet.tracked
    assert sheet.quote is not None and sheet.quote.session == NOW.date()
    assert sheet.session is not None and sheet.session.day == NOW.date()
    assert sheet.high_52w.price >= sheet.low_52w.price
    assert sheet.avg_volume_3m == 100 and sheet.volume_sessions > 55
    assert sheet.position is not None and sheet.position.quantity == D(1)
    assert 0 < sheet.position.weight <= 1
    assert sheet.realized_eur == 0 and sheet.pockets == []


def test_sheet_of_a_value_in_a_pocket_not_held(session, synced):
    nvda = synced[1]
    sheet = service.sheet(session, nvda, NOW)
    assert sheet.position is None and sheet.currency == "USD"
    assert [p.name for p in sheet.pockets] == ["IA"]
    assert sheet.quote is not None


def test_sheet_without_prices(session, synced):
    sheet = service.sheet(session, synced[3], NOW)
    assert sheet.quote is None and sheet.session is None and not sheet.tracked
    with pytest.raises(UnknownInstrumentError):
        service.sheet(session, 999, NOW)


def test_sheet_route(engine, synced):
    el = synced[0]
    http = TestClient(create_app(engine=engine, clock=lambda: NOW))
    body = http.get(f"/api/analysis/instruments/{el}").json()
    sheet = body["sheet"]
    assert body["price_error"] is None
    assert {"price", "change_pct", "as_of", "session", "stale"} <= set(sheet["quote"])
    assert {"open", "high", "low", "volume", "day"} <= set(sheet["session"])
    assert set(sheet["high_52w"]) == {"price", "day"}
    assert isinstance(sheet["position"]["quantity"], str)
    assert isinstance(sheet["realized_eur"], str)
    assert http.get("/api/analysis/instruments/999").status_code == 404
