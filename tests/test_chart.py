"""Analyse : graphique en chandeliers (périodes, moyennes mobiles) et tracés.

Base du conftest : EL.PA détenue (6 ans de quotidien et 20 jours de 5 min dans le faux
fournisseur, le cache garde 5 ans et 7 jours).
"""

from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from price_fakes import NOW
from sqlmodel import select

from stock_screener.analysis import service
from stock_screener.analysis.service import DrawingError, UnknownDrawingError
from stock_screener.api import create_app
from stock_screener.db.models import Drawing, Instrument
from stock_screener.domain.bars import Bar, session_ts
from stock_screener.domain.chart import chart_data, moving_average, resample
from stock_screener.domain.enums import DrawingKind
from stock_screener.domain.performance import Period
from stock_screener.prices import service as prices


@pytest.fixture
def el(session, portfolio, provider):
    prices.sync_tracked(session, provider, now=NOW)
    return portfolio[0].instrument_id


# --- Calculs purs -----------------------------------------------------------------------


def test_moving_average():
    assert moving_average([1, 2, 3, 4, 5], 3) == [None, None, 2, 3, 4]
    assert moving_average([1, 2], 3) == [None, None]


def test_resample_to_30_minutes():
    start = datetime(2026, 12, 4, 8, 0, tzinfo=UTC)
    bars = [
        Bar(start + timedelta(minutes=5 * i), 10 + i, 20 + i, 5 - i, 11 + i, 10) for i in range(7)
    ]
    out = resample(bars, timedelta(minutes=30))
    assert [b.ts for b in out] == [start, start + timedelta(minutes=30)]
    first = out[0]
    assert (first.open, first.high, first.low, first.close, first.volume) == (10, 25, 0, 16, 60)
    assert out[1].volume == 10


def daily(n: int, end: date) -> list[Bar]:
    days = [end - timedelta(days=i) for i in range(n * 2)]
    days = sorted(d for d in days if d.weekday() < 5)[-n:]
    return [Bar(session_ts(d), i, i + 1, i - 1, float(i), 100) for i, d in enumerate(days)]


def test_daily_period_with_averages_computed_on_the_whole_history():
    bars = daily(400, NOW.date())
    data = chart_data(Period.QUARTER, NOW, bars, [])
    assert data.interval == "1d" and data.ma_unit == "day"
    assert data.bars[0].ts.date() >= date(2026, 9, 4)
    assert [ma.length for ma in data.averages] == [10, 50, 100, 200]
    ma200 = data.averages[-1]
    assert len(ma200.values) == len(data.bars)
    # juste dès la première barre : moyenne des 200 clôtures précédentes (clôture = rang)
    first = len(bars) - len(data.bars)
    assert ma200.values[0] == pytest.approx(sum(range(first - 199, first + 1)) / 200)


def test_short_periods_have_no_average():
    data = chart_data(Period.MONTH, NOW, daily(400, NOW.date()), [])
    assert data.averages == [] and data.ma_unit is None


def test_long_periods_are_weekly():
    data = chart_data(Period.THREE_YEARS, NOW, daily(1000, NOW.date()), [])
    assert data.interval == "1wk" and data.ma_unit == "week"
    assert all(b.ts.weekday() == 0 for b in data.bars)
    assert data.averages[-1].values[0] is None  # pas 200 semaines avant le début


def test_intraday_periods_fall_back_to_daily():
    data = chart_data(Period.DAY, NOW, daily(30, NOW.date()), [])
    assert data.interval == "1d" and len(data.bars) == 10


def test_day_and_week_from_the_cache(session, el):
    day = service.chart(session, el, Period.DAY, NOW).data
    assert day.interval == "5m" and {b.ts.date() for b in day.bars} == {NOW.date()}
    week = service.chart(session, el, Period.WEEK, NOW).data
    assert week.interval == "30m"
    assert all(b.ts.minute in (0, 30) for b in week.bars)


# --- Tracés -----------------------------------------------------------------------------


def test_drawings(session, el):
    hline = service.add_drawing(session, el, DrawingKind.HLINE, 150.5)
    trend = service.add_drawing(session, el, DrawingKind.TREND, 120, t1=2000, t2=1000, p2=110)
    assert (trend.t1, trend.p1, trend.t2, trend.p2) == (1000, 110, 2000, 120)  # remis dans l'ordre
    assert [d.id for d in service.drawings(session, el)] == [hline.id, trend.id]
    service.delete_drawing(session, hline.id)
    assert [d.id for d in service.drawings(session, el)] == [trend.id]
    with pytest.raises(UnknownDrawingError):
        service.delete_drawing(session, hline.id)
    assert service.clear_drawings(session, el) == 1


@pytest.mark.parametrize(
    "kind, p1, t1, t2, p2",
    [
        (DrawingKind.HLINE, 0, None, None, None),
        (DrawingKind.HLINE, float("nan"), None, None, None),
        (DrawingKind.TREND, 10, 1000, None, 12),
        (DrawingKind.TREND, 10, 1000, 1000, 12),
        (DrawingKind.TREND, 10, 1000, 2000, -1),
    ],
)
def test_invalid_drawings(session, el, kind, p1, t1, t2, p2):
    with pytest.raises(DrawingError):
        service.add_drawing(session, el, kind, p1, t1=t1, t2=t2, p2=p2)


def test_drawings_go_with_their_value(session, el):
    lone = Instrument(name="SANS COTATION")  # ni cotation ni transaction : supprimable
    session.add(lone)
    session.commit()
    service.add_drawing(session, lone.id, DrawingKind.HLINE, 100)
    session.delete(lone)
    session.commit()
    assert session.exec(select(Drawing)).all() == []


# --- Routes -----------------------------------------------------------------------------


def test_routes(engine, el):
    http = TestClient(create_app(engine=engine, clock=lambda: NOW))
    body = http.get(f"/api/analysis/instruments/{el}/chart", params={"period": "6M"}).json()
    assert body["interval"] == "1d" and body["currency"] == "EUR" and body["ma_unit"] == "day"
    assert isinstance(body["bars"][0]["time"], str)
    assert {"open", "high", "low", "close", "volume"} <= set(body["bars"][0])
    assert [a["length"] for a in body["averages"]] == [10, 50, 100, 200]
    assert all(p["value"] is not None for a in body["averages"] for p in a["points"])
    day = http.get(f"/api/analysis/instruments/{el}/chart", params={"period": "1D"}).json()
    assert isinstance(day["bars"][0]["time"], int) and day["averages"] == []
    assert (
        http.get(f"/api/analysis/instruments/{el}/chart", params={"period": "2Y"}).status_code
        == 422
    )
    assert http.get("/api/analysis/instruments/999/chart").status_code == 404

    url = f"/api/analysis/instruments/{el}/drawings"
    created = http.post(url, json={"kind": "TREND", "t1": 1, "p1": 100, "t2": 2, "p2": 110})
    assert created.status_code == 201
    assert http.post(url, json={"kind": "HLINE", "p1": -5}).status_code == 422
    assert (
        http.post(
            "/api/analysis/instruments/999/drawings", json={"kind": "HLINE", "p1": 1}
        ).status_code
        == 404
    )
    assert http.post(url, json={"kind": "HLINE", "p1": 105}).status_code == 201
    assert [d["kind"] for d in http.get(url).json()] == ["TREND", "HLINE"]
    assert http.delete(f"/api/analysis/drawings/{created.json()['id']}").status_code == 204
    assert http.delete(f"/api/analysis/drawings/{created.json()['id']}").status_code == 404
    assert http.delete(url).status_code == 204
    assert http.get(url).json() == []
