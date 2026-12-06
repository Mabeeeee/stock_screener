"""Faux fournisseur de cours et données de test partagés (test_prices, test_refresher)."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal as D

from sqlmodel import select

from stock_screener.db.models import (
    Account,
    Instrument,
    Listing,
    PriceBar,
    Trade,
)
from stock_screener.domain.bars import Bar, session_ts
from stock_screener.domain.enums import AccountKind, BarInterval, Source, TradeKind
from stock_screener.providers.prices import FetchResult
from stock_screener.providers.yfinance_prices import NO_DATA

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
