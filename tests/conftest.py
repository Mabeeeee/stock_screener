"""Fixtures partagées : base temporaire, petit portefeuille et faux fournisseur de cours."""

from datetime import UTC, datetime, timedelta

import pytest
from price_fakes import NOW, FakeProvider, add_instrument, add_trade, daily_series, intraday_series
from sqlmodel import Session

from stock_screener.db import open_database
from stock_screener.db.models import Pocket, PocketMember
from stock_screener.domain.enums import BarInterval


@pytest.fixture
def engine(tmp_path):
    return open_database(tmp_path / "test.sqlite")


@pytest.fixture
def session(engine):
    with Session(engine) as session:
        yield session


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
