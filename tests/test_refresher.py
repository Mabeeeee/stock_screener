import time
from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from price_fakes import NOW, add_instrument, add_trade, bar, daily_series
from sqlmodel import Session

from stock_screener.api import create_app
from stock_screener.domain.bars import session_ts
from stock_screener.domain.enums import BarInterval
from stock_screener.domain.quotes import compute_quote
from stock_screener.prices import service
from stock_screener.prices.refresher import PriceRefresher
from stock_screener.prices.sessions import is_active

SATURDAY = datetime(2026, 12, 5, 10, 0, tzinfo=UTC)
PARIS_ONLY = datetime(2026, 12, 4, 9, 0, tzinfo=UTC)  # 10:00 à Paris, New York fermé


def utc(*args) -> datetime:
    return datetime(*args, tzinfo=UTC)


# --- Horaires de séance ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("mic", "moment", "active"),
    [
        ("XPAR", utc(2026, 12, 4, 7, 59), False),  # 8:59 à Paris
        ("XPAR", utc(2026, 12, 4, 8, 0), True),  # ouverture
        ("XPAR", utc(2026, 12, 4, 16, 59), True),  # 17:59 : marge après la clôture
        ("XPAR", utc(2026, 12, 4, 17, 0), False),  # 18:00
        ("XPAR", utc(2026, 12, 5, 10, 0), False),  # samedi
        ("XNAS", utc(2026, 12, 4, 14, 29), False),  # 9:29 à New York
        ("XNAS", utc(2026, 12, 4, 20, 45), True),  # 21:45 à Paris
        ("XNAS", utc(2026, 12, 4, 21, 29), True),  # 16:29 à New York
        ("XNAS", utc(2026, 12, 4, 21, 30), False),
        # Mars : New York est passé à l'heure d'été, pas encore Paris (écart de 5 h)
        ("XNAS", utc(2026, 3, 9, 13, 29), False),
        ("XNAS", utc(2026, 3, 9, 13, 30), True),  # 9:30 à New York, 14:30 à Paris
        ("XLON", utc(2026, 12, 4, 8, 0), True),
        ("YH:XYZ", utc(2026, 12, 4, 21, 0), True),  # place inconnue : 8:00 à 22:00 Paris
        ("YH:XYZ", utc(2026, 12, 4, 21, 30), False),
    ],
)
def test_trading_sessions(mic, moment, active):
    assert is_active(mic, moment) is active


# --- Dernier cours ---------------------------------------------------------------------


def days(*dates_closes):
    return [bar(session_ts(d), c) for d, c in dates_closes]


THU, FRI, MON = date(2026, 12, 3), date(2026, 12, 4), date(2026, 12, 7)


def test_quote_during_the_session():
    daily = days((THU, 100), (FRI, 103))  # la barre du jour, mise à jour en direct par Yahoo
    intraday = [bar(utc(2026, 12, 4, 14, 55), 102.9)]
    quote = compute_quote(daily, intraday)
    assert (quote.price, quote.previous_close, quote.session) == (103, 100, FRI)
    assert quote.change == 3 and quote.change_pct == pytest.approx(0.03)
    assert quote.as_of == utc(2026, 12, 4, 14, 55)  # l'heure vient du 5 min


def test_quote_after_the_close_is_the_official_close():
    """Cas réel EL.PA : dernière barre 5 min à 17:25 (170,80), fixing de 17:35 (171,70)."""
    daily = days((THU, 169.05), (FRI, 171.70))
    quote = compute_quote(daily, [bar(utc(2026, 12, 4, 16, 25), 170.80)])
    assert quote.price == 171.70 and quote.previous_close == 169.05


def test_quote_on_monday_compares_with_friday():
    daily = days((THU, 100), (FRI, 110))  # pas encore de barre quotidienne lundi
    quote = compute_quote(daily, [bar(utc(2026, 12, 7, 8, 30), 99)])
    assert (quote.price, quote.previous_close, quote.session) == (99, 110, MON)


def test_quote_before_the_open_keeps_the_last_session():
    daily = days((THU, 100), (FRI, 110))
    quote = compute_quote(daily, [bar(utc(2026, 12, 4, 16, 25), 109)])
    assert (quote.price, quote.previous_close, quote.session) == (110, 100, FRI)


def test_quote_from_daily_bars_only():
    quote = compute_quote(days((THU, 100), (FRI, 90)), [])
    assert (quote.price, quote.change_pct, quote.as_of) == (
        90,
        pytest.approx(-0.1),
        session_ts(FRI),
    )
    single = compute_quote(days((FRI, 90)), [])
    assert single.price == 90 and single.previous_close is None and single.change is None
    assert compute_quote([], []) is None


# --- Rafraîchisseur --------------------------------------------------------------------


def synced_tickers(provider, interval=BarInterval.D1) -> set[str]:
    return {t for tickers, i, _ in provider.calls if i is interval for t in tickers}


def test_first_tick_syncs_everything_even_when_markets_are_closed(engine, portfolio, provider):
    refresher = PriceRefresher(engine, provider)
    assert refresher.state().pending
    report = refresher.tick(SATURDAY)
    assert report is not None and report.bars_written > 0
    assert synced_tickers(provider) == {"EL.PA", "NVDA", "EURUSD=X"}
    state = refresher.state()
    assert not state.pending and not state.running
    assert state.last_success_at == SATURDAY and state.last_error is None
    assert state.open_markets == [] and state.next_run_at is None

    provider.calls.clear()
    assert refresher.tick(SATURDAY + timedelta(minutes=10)) is None  # week-end : rien
    assert provider.calls == []


def test_only_active_markets_every_five_minutes(engine, portfolio, provider):
    refresher = PriceRefresher(engine, provider)
    refresher.tick(PARIS_ONLY)
    assert refresher.state().open_markets == ["XPAR"]
    assert refresher.state().next_run_at == PARIS_ONLY + timedelta(minutes=5)

    provider.calls.clear()
    assert refresher.tick(PARIS_ONLY + timedelta(minutes=2)) is None  # pas encore l'heure
    assert provider.calls == []

    refresher.tick(PARIS_ONLY + timedelta(minutes=5))
    assert synced_tickers(provider) == {"EL.PA"}  # NVDA (New York fermé) ni taux USD
    assert synced_tickers(provider, BarInterval.M5) == {"EL.PA"}


def test_late_wake_up_runs_immediately(engine, portfolio, provider):
    """Mac en veille : au réveil, la mise à jour en retard est faite au premier passage."""
    refresher = PriceRefresher(engine, provider)
    refresher.tick(PARIS_ONLY)
    provider.calls.clear()
    assert refresher.tick(PARIS_ONLY + timedelta(hours=2)) is not None
    assert synced_tickers(provider) == {"EL.PA"}


def test_new_value_without_prices_is_loaded_right_away_once(engine, session, portfolio, provider):
    refresher = PriceRefresher(engine, provider)
    refresher.tick(SATURDAY)

    asml, _ = add_instrument(session, "ASML", "ASML.AS", mic="XAMS")
    add_trade(session, asml, utc(2026, 12, 1, 9, 0))
    ghost, _ = add_instrument(session, "SANS COURS", "GHOST.PA")
    add_trade(session, ghost, utc(2026, 12, 1, 9, 0))
    session.commit()
    provider.data[("ASML.AS", BarInterval.D1)] = daily_series(30, date(2026, 12, 4))
    provider.calls.clear()

    report = refresher.tick(SATURDAY + timedelta(minutes=1))  # week-end, pourtant chargé
    assert synced_tickers(provider) == {"ASML.AS", "GHOST.PA"}
    assert "GHOST.PA" in report.failures
    provider.calls.clear()
    assert refresher.tick(SATURDAY + timedelta(minutes=2)) is None  # GHOST non retenté
    assert provider.calls == []


def test_failure_is_kept_in_the_state_then_cleared(engine, portfolio, provider):
    refresher = PriceRefresher(engine, provider)
    provider.errors = {t: "échec du téléchargement : hors ligne" for t in ("EL.PA", "NVDA")}
    refresher.tick(PARIS_ONLY)
    state = refresher.state()
    assert state.last_error == "Aucun cours récupéré : échec du téléchargement : hors ligne"
    assert state.last_success_at is None and set(state.failures) >= {"EL.PA", "NVDA"}

    provider.errors = {}
    refresher.tick(PARIS_ONLY + timedelta(minutes=5))
    state = refresher.state()
    assert state.last_error is None and state.failures == {}
    assert state.last_success_at == PARIS_ONLY + timedelta(minutes=5)


def test_unexpected_error_does_not_break_the_refresher(engine, portfolio, provider):
    class Broken:
        name = "broken"

        def history(self, *args, **kwargs):
            raise RuntimeError("boum")

    refresher = PriceRefresher(engine, Broken())
    assert refresher.tick(PARIS_ONLY) is None
    assert refresher.state().last_error == "boum" and not refresher.state().running


def test_manual_trigger_forces_a_full_sync(engine, portfolio, provider):
    refresher = PriceRefresher(engine, provider)
    refresher.tick(SATURDAY)
    provider.calls.clear()
    assert refresher.trigger().pending
    refresher.tick(SATURDAY + timedelta(minutes=1))
    assert synced_tickers(provider) == {"EL.PA", "NVDA", "EURUSD=X"}
    assert not refresher.state().pending


def test_one_sync_at_a_time(engine, portfolio, provider):
    refresher = PriceRefresher(engine, provider)
    with refresher._sync_lock:  # une synchronisation déjà en cours
        assert refresher.tick(SATURDAY) is None
    assert provider.calls == []


def test_background_thread_starts_and_stops(engine, portfolio, provider):
    refresher = PriceRefresher(engine, provider, clock=lambda: SATURDAY, tick_seconds=0.05)
    refresher.start()
    try:
        deadline = time.monotonic() + 5
        while refresher.state().last_success_at is None and time.monotonic() < deadline:
            time.sleep(0.02)
        assert refresher.state().last_success_at == SATURDAY
    finally:
        refresher.stop()
    assert not refresher._thread.is_alive()


# --- Routes HTTP -----------------------------------------------------------------------


@pytest.fixture
def client(engine, portfolio, provider):
    refresher = PriceRefresher(engine, provider)
    app = create_app(engine=engine, price_provider=provider, refresher=refresher, clock=lambda: NOW)
    return TestClient(app), refresher


def test_refresh_routes(client):
    http, refresher = client
    assert http.get("/api/status").json()["prices_refreshing"] is True  # au lancement
    refresher.tick(SATURDAY)
    status = http.get("/api/status").json()
    assert status["prices_refreshing"] is False and status["prices_error"] is None

    body = http.get("/api/prices/status").json()
    assert body["last_success_at"].startswith("2026-12-05T10:00")
    response = http.post("/api/prices/refresh")
    assert response.status_code == 202 and response.json()["pending"] is True
    assert http.get("/api/status").json()["prices_refreshing"] is True


def test_refresh_routes_without_refresher(engine):
    http = TestClient(create_app(engine=engine))
    assert http.get("/api/prices/status").status_code == 503
    assert http.post("/api/prices/refresh").status_code == 503
    assert http.get("/api/status").json()["prices_refreshing"] is False


def test_quotes_route(client, engine, portfolio):
    http, refresher = client
    el_listing, nvda_listing, orphan = portfolio
    ids = [el_listing.instrument_id, nvda_listing.instrument_id, orphan.id]
    query = ",".join(map(str, ids))

    before = http.get(f"/api/quotes?instrument_ids={query}").json()
    assert before[0]["price"] is None and before[0]["stale"] is True  # Paris en séance, rien
    orphan_quote = before[2]  # cotation de référence sans ticker
    assert orphan_quote["ticker"] is None and orphan_quote["price"] is None
    assert orphan_quote["stale"] is False

    refresher.tick(NOW)
    quotes = http.get(f"/api/quotes?instrument_ids={query}").json()
    el = quotes[0]
    assert el["ticker"] == "EL.PA" and el["currency"] == "EUR"
    assert el["as_of"].startswith("2026-12-04T14:55") and el["stale"] is False
    assert el["previous_close"] is not None and el["change_pct"] is not None
    assert quotes[1]["currency"] == "USD"
    assert http.get("/api/quotes?instrument_ids=1,x").status_code == 422


def test_bars_route(client, portfolio):
    http, refresher = client
    el_listing, *_ = portfolio
    refresher.tick(NOW)
    url = f"/api/listings/{el_listing.id}/bars"

    daily = http.get(url, params={"interval": "1d", "start": "2026-12-01"}).json()
    assert [b["time"] for b in daily["bars"]] == [
        "2026-12-01",
        "2026-12-02",
        "2026-12-03",
        "2026-12-04",
    ]
    assert daily["ticker"] == "EL.PA" and daily["interval"] == "1d"

    intraday = http.get(url, params={"interval": "5m"}).json()["bars"]
    assert intraday[-1]["time"] == int(utc(2026, 12, 4, 14, 55).timestamp())

    weekly = http.get(url, params={"interval": "1wk", "start": "2026-11-23"}).json()["bars"]
    assert [b["time"] for b in weekly] == ["2026-11-23", "2026-11-30"]

    assert http.get("/api/listings/9999/bars").status_code == 404
    assert http.get(url, params={"interval": "1h"}).status_code == 422


def test_quotes_as_of_reflects_the_refresh(engine, portfolio, provider):
    with Session(engine) as session:
        assert service.quotes_as_of(session) is None
    PriceRefresher(engine, provider).tick(NOW)
    with Session(engine) as session:
        assert service.quotes_as_of(session) == NOW - timedelta(minutes=5)
