from datetime import UTC, date, datetime, timedelta
from decimal import Decimal as D

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from stock_screener.api import create_app
from stock_screener.db import open_database
from stock_screener.db.models import (
    Account,
    FxBar,
    Instrument,
    Listing,
    Pocket,
    PocketMember,
    PriceBar,
    Trade,
)
from stock_screener.domain.bars import Bar, session_ts, weekly_from_daily
from stock_screener.domain.currency import fx_ticker, major_currency
from stock_screener.domain.enums import AccountKind, BarInterval, Source, TradeKind
from stock_screener.prices import service
from stock_screener.providers.prices import FetchResult
from stock_screener.providers.yfinance_prices import NO_DATA, YFinanceProvider, frame_to_result

NOW = datetime(2026, 12, 4, 15, 0, tzinfo=UTC)  # vendredi, séance en cours


def bar(ts: datetime, close: float, volume: int | None = 100) -> Bar:
    return Bar(ts, close, close + 1, close - 1, close, volume)


def daily_series(days: int, end: date, close=100.0) -> list[Bar]:
    """Une barre par jour ouvré, de `end - days` à `end`."""
    out = []
    for i in range(days, -1, -1):
        day = end - timedelta(days=i)
        if day.weekday() < 5:
            out.append(bar(session_ts(day), close + len(out)))
    return out


def intraday_series(start: datetime, end: datetime, close=100.0) -> list[Bar]:
    out, ts = [], start
    while ts < end:
        out.append(bar(ts, close + len(out) / 100))
        ts += timedelta(minutes=5)
    return out


class FakeProvider:
    """Fournisseur en mémoire : renvoie les barres à partir de `start`, note les appels."""

    name = "fake"

    def __init__(self):
        self.data: dict[tuple[str, BarInterval], list[Bar]] = {}
        self.errors: dict[str, str] = {}
        self.calls: list[tuple[tuple[str, ...], BarInterval, datetime]] = []

    def history(self, tickers, interval, start, end=None) -> FetchResult:
        self.calls.append((tuple(tickers), interval, start))
        result = FetchResult()
        for ticker in tickers:
            if ticker in self.errors:
                result.errors[ticker] = self.errors[ticker]
                continue
            floor = session_ts(start.date()) if interval is BarInterval.D1 else start
            bars = [b for b in self.data.get((ticker, interval), []) if b.ts >= floor]
            if bars:
                result.bars[ticker] = bars
            else:
                result.errors[ticker] = NO_DATA
        return result

    def starts(self, interval) -> dict[str, datetime]:
        return {t: start for tickers, i, start in self.calls if i is interval for t in tickers}


@pytest.fixture
def engine(tmp_path):
    return open_database(tmp_path / "test.sqlite")


@pytest.fixture
def session(engine):
    with Session(engine) as session:
        yield session


def add_instrument(session, name, ticker, currency="EUR", mic="XPAR", is_pricing=True):
    instrument = Instrument(name=name)
    session.add(instrument)
    session.flush()
    listing = Listing(
        instrument_id=instrument.id,
        mic=mic,
        ticker=ticker,
        currency=currency,
        is_pricing=is_pricing,
    )
    session.add(listing)
    session.flush()
    return instrument, listing


def add_trade(session, instrument, executed_at):
    account = session.exec(select(Account)).first()
    if account is None:
        account = Account(broker="fortuneo", number="000", kind=AccountKind.PEA, label="PEA")
        session.add(account)
        session.flush()
    session.add(
        Trade(
            account_id=account.id,
            instrument_id=instrument.id,
            kind=TradeKind.BUY,
            executed_at=executed_at,
            quantity=D(1),
            price=D(100),
            currency="EUR",
            gross_eur=D(100),
            net_eur=D(100),
            source=Source.MANUAL,
        )
    )
    session.flush()


def stored(session, listing, interval=BarInterval.D1) -> list[PriceBar]:
    return session.exec(
        select(PriceBar)
        .where(PriceBar.listing_id == listing.id, PriceBar.interval == interval)
        .order_by(PriceBar.ts)
    ).all()


@pytest.fixture
def portfolio(session):
    """EL.PA détenue (EUR), NVDA dans une poche (USD), une valeur sans ticker."""
    el, el_listing = add_instrument(session, "ESSILORLUXOTTICA", "EL.PA")
    add_trade(session, el, datetime(2025, 3, 10, 9, 30, tzinfo=UTC))
    nvda, nvda_listing = add_instrument(session, "NVIDIA", "NVDA", currency="USD", mic="XNAS")
    pocket = Pocket(name="IA")
    session.add(pocket)
    session.flush()
    session.add(PocketMember(pocket_id=pocket.id, instrument_id=nvda.id))
    orphan, _ = add_instrument(session, "SANS TICKER", None)
    add_trade(session, orphan, datetime(2025, 3, 10, 9, 30, tzinfo=UTC))
    add_instrument(session, "NON SUIVIE", "OR.PA")  # ni transaction ni poche
    session.commit()
    return el_listing, nvda_listing, orphan


@pytest.fixture
def provider():
    fake = FakeProvider()
    for ticker in ("EL.PA", "NVDA", "EURUSD=X"):
        fake.data[(ticker, BarInterval.D1)] = daily_series(6 * 366, NOW.date())
        fake.data[(ticker, BarInterval.M5)] = intraday_series(NOW - timedelta(days=20), NOW)
    return fake


# --- Domaine ---------------------------------------------------------------------------


def test_weekly_bars_are_built_from_daily():
    days = [
        Bar(session_ts(date(2026, 11, 25)), 10, 12, 9, 11, 100),  # mercredi
        Bar(session_ts(date(2026, 11, 27)), 11, 15, 10, 14, None),  # vendredi
        Bar(session_ts(date(2026, 12, 2)), 14, 14, 8, 9, 50),  # mardi (lundi férié)
    ]
    weeks = weekly_from_daily(reversed(days))
    assert weeks == [
        Bar(session_ts(date(2026, 11, 23)), 10, 15, 9, 14, 100),
        Bar(session_ts(date(2026, 11, 30)), 14, 14, 8, 9, 50),
    ]


def test_weekly_bars_of_nothing():
    assert weekly_from_daily([]) == []


def test_currencies():
    assert major_currency("GBp") == ("GBP", 100)
    assert major_currency("USD") == ("USD", 1)
    assert fx_ticker("USD") == "EURUSD=X"


# --- yfinance : conversion et nouvelles tentatives -------------------------------------


def yahoo_frame(index, per_ticker: dict[str, list[tuple]]) -> pd.DataFrame:
    fields = ["Open", "High", "Low", "Close", "Adj Close", "Volume"]
    columns = pd.MultiIndex.from_product([list(per_ticker), fields])
    rows = [[v for t in per_ticker for v in per_ticker[t][i]] for i in range(len(index))]
    return pd.DataFrame(rows, index=index, columns=columns)


def test_daily_frame_uses_session_dates_and_close_not_adjusted():
    nan = float("nan")
    index = pd.DatetimeIndex(["2026-12-03", "2026-12-04"])
    frame = yahoo_frame(
        index,
        {
            "EL.PA": [
                (169, 170.5, 167, 169.05, 160.0, 518830),
                (170.8, 173.1, 168.2, 171.7, 163, nan),
            ],
            "NVDA": [(nan,) * 6, (180, 182, 179, 181, 181, 1000)],  # jour férié d'une place
            "DEAD.PA": [(nan,) * 6, (nan,) * 6],
        },
    )
    result = frame_to_result(frame, ["EL.PA", "NVDA", "DEAD.PA", "ABSENT"], BarInterval.D1)
    assert result.bars["EL.PA"] == [
        Bar(datetime(2026, 12, 3, tzinfo=UTC), 169, 170.5, 167, 169.05, 518830),
        Bar(datetime(2026, 12, 4, tzinfo=UTC), 170.8, 173.1, 168.2, 171.7, None),
    ]
    assert [b.ts.day for b in result.bars["NVDA"]] == [4]
    assert result.errors == {"DEAD.PA": NO_DATA, "ABSENT": NO_DATA}


def test_daily_frame_with_exchange_timezone_keeps_the_local_date():
    index = pd.DatetimeIndex(["2026-12-03 00:00"]).tz_localize("Europe/Paris")
    frame = yahoo_frame(index, {"EL.PA": [(1, 2, 0.5, 1.5, 1.5, 10)]})
    assert frame_to_result(frame, ["EL.PA"], BarInterval.D1).bars["EL.PA"][0].ts == datetime(
        2026, 12, 3, tzinfo=UTC
    )


def test_intraday_frame_is_converted_to_utc():
    index = pd.DatetimeIndex(["2026-12-04 11:20"]).tz_localize("America/New_York")
    frame = yahoo_frame(index, {"EL.PA": [(171.4, 171.4, 170.8, 170.8, 170.8, 12290)]})
    single = frame["EL.PA"]  # un seul niveau de colonnes
    for f in (frame, single):
        bars = frame_to_result(f, ["EL.PA"], BarInterval.M5).bars["EL.PA"]
        assert bars[0].ts == datetime(2026, 12, 4, 16, 20, tzinfo=UTC)


def test_provider_retries_then_reports_every_ticker():
    attempts, sleeps = [], []

    def flaky(tickers, interval, start, end):
        attempts.append(tickers)
        if len(attempts) < 3:
            raise ConnectionError("Too Many Requests")
        return yahoo_frame(pd.DatetimeIndex(["2026-12-04"]), {"EL.PA": [(1, 2, 0.5, 1.5, 1.5, 10)]})

    provider = YFinanceProvider(download=flaky, sleep=sleeps.append)
    result = provider.history(["EL.PA", "EL.PA"], BarInterval.D1, NOW)
    assert len(attempts) == 3 and attempts[0] == ["EL.PA"]
    assert sleeps == [2.0, 4.0]
    assert len(result.bars["EL.PA"]) == 1

    def down(*_):
        raise ConnectionError("hors ligne")

    result = YFinanceProvider(download=down, sleep=lambda _: None).history(
        ["EL.PA", "NVDA"], BarInterval.M5, NOW
    )
    assert set(result.errors) == {"EL.PA", "NVDA"} and not result.bars
    assert "hors ligne" in result.errors["NVDA"]


def test_provider_refuses_weekly():
    with pytest.raises(ValueError):
        YFinanceProvider(download=lambda *_: None).history(["X"], BarInterval.W1, NOW)


# --- Synchronisation -------------------------------------------------------------------


def test_tracked_listings(session, portfolio):
    *_, orphan = portfolio
    listings, unpriced = service.pricing_listings(session, service.tracked_instrument_ids(session))
    assert {listing.ticker for listing in listings} == {"EL.PA", "NVDA"}
    assert unpriced == [orphan.id]


def test_first_sync_loads_history_and_fx(session, portfolio, provider):
    el_listing, _, orphan = portfolio
    report = service.sync_tracked(session, provider, now=NOW)

    assert report.failures == {}
    assert report.unpriced == [orphan.id]
    daily_starts = provider.starts(BarInterval.D1)
    # 5 ans, sauf EL.PA : sa première transaction (mars 2025) est dans la fenêtre → 5 ans aussi
    assert daily_starts["NVDA"] == session_ts((NOW - service.DAILY_DEPTH).date())
    assert provider.starts(BarInterval.M5)["EL.PA"] == NOW - service.INTRADAY_DEPTH
    assert stored(session, el_listing)[-1].ts == session_ts(NOW.date())
    intraday = stored(session, el_listing, BarInterval.M5)
    assert intraday[0].ts == NOW - service.INTRADAY_DEPTH
    # taux EUR/USD pour valoriser NVDA, pas de taux pour l'euro
    currencies = set(session.exec(select(FxBar.currency)).all())
    assert currencies == {"USD"}
    assert report.fx_bars_written > 0


def test_history_goes_back_to_the_first_trade(session, portfolio, provider):
    el_listing, *_ = portfolio
    old = datetime(2019, 6, 3, 9, 0, tzinfo=UTC)
    add_trade(session, session.get(Instrument, el_listing.instrument_id), old)
    session.commit()
    service.sync_tracked(session, provider, now=NOW)
    assert provider.starts(BarInterval.D1)["EL.PA"] == session_ts(old.date())
    assert provider.starts(BarInterval.D1)["NVDA"] == session_ts((NOW - service.DAILY_DEPTH).date())


def test_second_sync_is_incremental_and_overwrites_the_live_bar(session, portfolio, provider):
    el_listing, *_ = portfolio
    service.sync_tracked(session, provider, now=NOW)
    count = len(stored(session, el_listing))

    # 30 minutes plus tard : la barre du jour a bougé, de nouvelles barres 5 min sont arrivées
    later = NOW + timedelta(minutes=30)
    today = session_ts(NOW.date())
    daily = provider.data[("EL.PA", BarInterval.D1)]
    daily[-1] = bar(today, 999.0)
    provider.data[("EL.PA", BarInterval.M5)] += intraday_series(NOW, later)
    provider.calls.clear()
    service.sync_tracked(session, provider, now=later)

    yesterday = session_ts(date(2026, 12, 3))
    assert provider.starts(BarInterval.D1)["EL.PA"] == yesterday  # avant-dernière barre
    assert len(stored(session, el_listing)) == count
    assert stored(session, el_listing)[-1].close == 999.0
    m5 = stored(session, el_listing, BarInterval.M5)
    assert m5[-1].ts == later - timedelta(minutes=5)
    assert provider.starts(BarInterval.M5)["EL.PA"] == NOW - timedelta(minutes=10)


def test_split_reloads_the_whole_history(session, portfolio, provider):
    el_listing, *_ = portfolio
    service.sync_tracked(session, provider, now=NOW)
    first_ts = stored(session, el_listing)[0].ts

    # division par 2 : Yahoo réajuste tout l'historique
    for interval in (BarInterval.D1, BarInterval.M5):
        key = ("EL.PA", interval)
        provider.data[key] = [bar(b.ts, b.close / 2) for b in provider.data[key]]
    provider.calls.clear()
    report = service.sync_tracked(session, provider, now=NOW)

    assert report.reloaded == ["EL.PA"]
    bars = stored(session, el_listing)
    assert bars[0].ts == first_ts
    assert bars[0].close == provider.data[("EL.PA", BarInterval.D1)][-len(bars)].close
    assert stored(session, el_listing, BarInterval.M5)[0].ts == NOW - service.INTRADAY_DEPTH


def test_failure_keeps_the_cache(session, portfolio, provider):
    el_listing, *_ = portfolio
    service.sync_tracked(session, provider, now=NOW)
    before = len(stored(session, el_listing))
    provider.errors["EL.PA"] = "échec du téléchargement : hors ligne"
    report = service.sync_tracked(session, provider, now=NOW + timedelta(minutes=5))
    assert report.failures == {"EL.PA": "échec du téléchargement : hors ligne"}
    assert len(stored(session, el_listing)) == before
    assert report.bars_written > 0  # NVDA continue


def test_old_intraday_bars_are_purged(session, portfolio, provider):
    el_listing, *_ = portfolio
    service.sync_tracked(session, provider, now=NOW)
    later = NOW + timedelta(days=5)
    report = service.sync_tracked(session, provider, now=later)
    assert report.purged > 0
    assert stored(session, el_listing, BarInterval.M5)[0].ts >= later - service.INTRADAY_RETENTION


# --- Lecture ---------------------------------------------------------------------------


def test_load_bars_and_quotes_as_of(session, portfolio, provider):
    el_listing, *_ = portfolio
    assert service.quotes_as_of(session) is None
    service.sync_tracked(session, provider, now=NOW)
    weekly = service.load_bars(session, el_listing.id, BarInterval.W1)
    assert all(b.ts.weekday() == 0 for b in weekly)
    assert weekly[-1].close == stored(session, el_listing)[-1].close
    recent = service.load_bars(
        session, el_listing.id, BarInterval.D1, start=session_ts(date(2026, 12, 1))
    )
    assert [b.ts.day for b in recent] == [1, 2, 3, 4]
    assert service.quotes_as_of(session) == NOW - timedelta(minutes=5)


def test_status_reports_quotes_as_of(engine, portfolio, provider):
    client = TestClient(create_app(engine=engine, price_provider=provider))
    assert client.get("/api/status").json()["quotes_as_of"] is None
    with Session(engine) as session:
        service.sync_tracked(session, provider, now=NOW)
    body = client.get("/api/status").json()
    assert body["quotes_as_of"].startswith("2026-12-04T14:55")
    assert body["data_source"] == "fake"


# --- Vrais services (make test-network) ------------------------------------------------


@pytest.mark.network
def test_yahoo_still_answers():
    """Alerte si Yahoo change son format : Paris, Amsterdam, NASDAQ et un taux de change."""
    provider = YFinanceProvider()
    tickers = ["EL.PA", "ASML.AS", "NVDA", "EURUSD=X"]
    now = datetime.now(UTC)
    daily = provider.history(tickers, BarInterval.D1, now - timedelta(days=15))
    assert daily.errors == {}
    for ticker in tickers:
        bars = daily.bars[ticker]
        assert len(bars) >= 5
        assert all(b.ts.time().hour == 0 and b.close > 0 for b in bars)
        if not ticker.endswith("=X"):  # en change, Yahoo donne parfois close > high
            assert all(b.low <= b.close <= b.high for b in bars)
    intraday = provider.history(tickers, BarInterval.M5, now - timedelta(days=5))
    assert intraday.errors == {}
    assert all(b.ts.minute % 5 == 0 for b in intraday.bars["EL.PA"])
