"""Calculs avec les cours : exemples calculés à la main (voir docs/calculs.md)."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal as D

import pytest
from price_fakes import bar

from stock_screener.domain.bars import session_ts
from stock_screener.domain.enums import TradeKind
from stock_screener.domain.performance import (
    Period,
    Point,
    build_points,
    evaluate,
    period_start,
)
from stock_screener.domain.positions import PARIS, TradeEvent, TtfEvent
from stock_screener.domain.valuation import (
    AccountEvents,
    PriceSource,
    asof,
    availability,
    holdings_at,
    price_at,
)

FRI, MON, TUE, WED = date(2026, 10, 30), date(2026, 11, 2), date(2026, 11, 3), date(2026, 11, 4)
EL = 1


def at(day: date, hour: int = 10, minute: int = 0) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=PARIS)


def daily_points(*days: date) -> list[Point]:
    return [Point(session_ts(d) + timedelta(days=1), d.isoformat()) for d in days]


def closes(**by_day) -> list[tuple[datetime, float]]:
    """closes(FRI=98, MON=100) -> cours quotidiens disponibles à la fin de leur journée."""
    days = {"FRI": FRI, "MON": MON, "TUE": TUE, "WED": WED}
    return [(session_ts(days[k]) + timedelta(days=1), v) for k, v in by_day.items()]


_ids = iter(range(1, 10_000))


def trade(kind, when, qty, net, instrument=EL) -> TradeEvent:
    return TradeEvent(next(_ids), instrument, kind, when, D(qty), D(net))


def one_account(*trades, ttfs=()) -> dict[int, AccountEvents]:
    return {1: AccountEvents(list(trades), list(ttfs))}


def run(points, trades, prices, ttfs=(), divisor=1, fx=None, instrument=EL):
    sources = {instrument: PriceSource(prices, divisor, fx)} if prices is not None else {}
    return evaluate(points, one_account(*trades, ttfs=ttfs), sources)


# --- Performance : neutralisation des achats et ventes ---------------------------------


def test_buy_then_rise():
    """Achat de 10 titres à 100 € (+5 € de frais) lundi, 110 € mardi."""
    perf = run(
        daily_points(FRI, MON, TUE),
        [trade(TradeKind.BUY, at(MON), 10, "1005")],
        closes(FRI=98, MON=100, TUE=110),
    )
    values = [(p.value_eur, p.gain_eur) for p in perf.points]
    assert values == [(0, 0), (1000, -5), (1100, 95)]  # les frais sont une perte
    assert perf.points[1].return_pct == pytest.approx(1000 / 1005 - 1)
    assert perf.return_pct == pytest.approx(1000 / 1005 * 1.1 - 1)  # ≈ +9,45 %
    assert perf.gain_eur == 95


def test_partial_sale_counts_realized_and_unrealized():
    """10 titres à 100 € (coût 1 000 €) ; vente de 5 à 120 € (595 € nets), puis 130 €."""
    perf = run(
        daily_points(FRI, MON, TUE),
        [
            trade(TradeKind.OPENING, at(FRI, 9), 10, "1000"),
            trade(TradeKind.SELL, at(MON, 15), 5, "595"),
        ],
        closes(FRI=100, MON=120, TUE=130),
    )
    assert [p.value_eur for p in perf.points] == [1000, 600, 650]
    assert perf.points[1].return_pct == pytest.approx((600 + 595) / 1000 - 1)  # +19,5 %
    # 245 € = plus-value réalisée (595 - 500) + latente (650 - 500)
    assert perf.gain_eur == pytest.approx(245)
    held = holdings_at(
        one_account(
            trade(TradeKind.OPENING, at(FRI, 9), 10, "1000"),
            trade(TradeKind.SELL, at(MON, 15), 5, "595"),
        )
    )[EL]
    assert held.realized_pnl_eur + (650 - held.cost_eur) == 245


def test_round_trip_within_a_day():
    """Achat 1 000 € puis vente 1 050 € le même jour : +5 %, +50 €, rien en portefeuille."""
    perf = run(
        daily_points(FRI, MON),
        [
            trade(TradeKind.BUY, at(MON, 10), 10, "1000"),
            trade(TradeKind.SELL, at(MON, 15), 10, "1050"),
        ],
        closes(FRI=100, MON=103),
    )
    assert perf.end_value_eur == 0
    assert perf.gain_eur == 50 and perf.return_pct == pytest.approx(0.05)


def test_sale_of_everything():
    perf = run(
        daily_points(FRI, MON),
        [
            trade(TradeKind.OPENING, at(FRI, 9), 10, "900"),
            trade(TradeKind.SELL, at(MON), 10, "1020"),
        ],
        closes(FRI=100, MON=99),
    )
    assert perf.return_pct == pytest.approx(1020 / 1000 - 1)  # encaissé / valeur de vendredi
    assert perf.gain_eur == pytest.approx(20)


def test_usd_position_includes_the_currency_effect():
    """10 titres à 100 $ ; l'euro passe de 1,25 $ à 1,00 $ : +25 % sans que le cours bouge."""
    perf = run(
        daily_points(FRI, MON),
        [trade(TradeKind.OPENING, at(FRI, 9), 10, "800")],
        closes(FRI=100, MON=100),
        fx=closes(FRI=1.25, MON=1.0),
    )
    assert [p.value_eur for p in perf.points] == [800, 1000]
    assert perf.return_pct == pytest.approx(0.25)


def test_pence_are_converted():
    source = PriceSource(closes(FRI=250), divisor=100, fx=closes(FRI=0.8))
    priced = price_at(source, [session_ts(MON)])
    assert priced.native == [250] and priced.eur == [pytest.approx(3.125)]  # 2,50 £ / 0,8


def test_ttf_is_a_cost_of_the_day():
    perf = run(
        daily_points(FRI, MON),
        [trade(TradeKind.BUY, at(MON), 10, "1000")],
        closes(FRI=100, MON=100),
        ttfs=[TtfEvent(EL, MON, D("4"))],
    )
    assert perf.gain_eur == -4
    assert perf.return_pct == pytest.approx(1000 / 1004 - 1)


def test_undated_opening_enters_at_market_value():
    """Ouverture saisie sans date lundi (10 titres, PRU 50 €, cours 100 €) : pas de faux gain."""
    opening = TradeEvent(9001, EL, TradeKind.OPENING, at(MON, 11), D(10), D(500), date_known=False)
    perf = run(daily_points(FRI, MON, TUE), [opening], closes(FRI=100, MON=100, TUE=110))
    assert [p.gain_eur for p in perf.points] == [0, 0, 100]
    assert perf.return_pct == pytest.approx(0.10)
    assert holdings_at(one_account(opening))[EL].pru == 50  # le PRU, lui, reste le tien


def test_value_without_price_is_its_cost():
    perf = run(daily_points(FRI, MON), [trade(TradeKind.OPENING, at(FRI, 9), 3, "300")], None)
    assert [p.value_eur for p in perf.points] == [300, 300]
    assert perf.gain_eur == 0 and perf.return_pct == 0


def test_portfolio_created_during_the_period_starts_the_day_before():
    perf = run(
        daily_points(FRI, MON, TUE, WED),
        [trade(TradeKind.BUY, at(TUE), 1, "100")],
        closes(FRI=1, MON=1, TUE=100, WED=101),
    )
    assert [p.label for p in perf.points] == [MON.isoformat(), TUE.isoformat(), WED.isoformat()]
    assert perf.return_pct == pytest.approx(0.01)


def test_contribution_of_each_value():
    """Perf. jour d'une ligne : un seul pas, achat du jour compté au prix payé."""
    other = 2
    perf = evaluate(
        daily_points(FRI, MON),
        one_account(
            trade(TradeKind.OPENING, at(FRI, 9), 10, "1000"),
            trade(TradeKind.BUY, at(MON), 2, "210", instrument=other),
        ),
        {
            EL: PriceSource(closes(FRI=100, MON=103)),
            other: PriceSource(closes(FRI=100, MON=100)),
        },
    )
    el, new = perf.contributions[EL], perf.contributions[other]
    assert (el.gain_eur, el.return_pct) == (30, pytest.approx(0.03))
    assert (new.gain_eur, new.return_pct) == (-10, pytest.approx(200 / 210 - 1))
    assert perf.gain_eur == el.gain_eur + new.gain_eur


def test_accounts_are_added_up():
    accounts = {
        1: AccountEvents([trade(TradeKind.BUY, at(MON), 10, "1000")], []),  # PEA
        2: AccountEvents([trade(TradeKind.BUY, at(TUE), 10, "1200")], []),  # CTO
    }
    held = holdings_at(accounts)[EL]
    assert held.quantity == 20 and held.pru == 110


# --- Disponibilité des cours -----------------------------------------------------------


def test_availability_of_prices():
    intraday = [
        bar(datetime(2026, 12, 4, 16, 20, tzinfo=UTC), 170.9),
        bar(datetime(2026, 12, 4, 16, 25, tzinfo=UTC), 170.8),
    ]
    daily = [bar(session_ts(date(2026, 12, 3)), 169.05), bar(session_ts(date(2026, 12, 4)), 171.7)]
    series = availability(daily, intraday)
    assert series == [
        (datetime(2026, 12, 4, 0, 0, tzinfo=UTC), 169.05),  # séance du 3 : fin de journée
        (datetime(2026, 12, 4, 16, 25, tzinfo=UTC), 170.9),
        (datetime(2026, 12, 4, 16, 30, tzinfo=UTC), 170.8),
        (datetime(2026, 12, 4, 16, 30, tzinfo=UTC), 171.7),  # clôture officielle, l'emporte
    ]
    moments = [datetime(2026, 12, 4, h, m, tzinfo=UTC) for h, m in ((9, 0), (16, 28), (16, 30))]
    assert asof(moments, series) == [169.05, 170.9, 171.7]
    assert asof([datetime(2026, 12, 1, tzinfo=UTC)], series) == [None]


# --- Points des courbes ----------------------------------------------------------------


NOW = datetime(2026, 12, 4, 15, 0, tzinfo=UTC)  # vendredi 16:00 à Paris


def test_period_starts():
    today = date(2026, 3, 31)
    assert period_start(Period.MONTH, today) == date(2026, 2, 28)
    assert period_start(Period.QUARTER, today) == date(2025, 12, 31)
    assert period_start(Period.YTD, today) == date(2026, 1, 1)
    assert period_start(Period.FIVE_YEARS, today) == date(2021, 3, 31)
    assert period_start(Period.WEEK, today) == date(2026, 3, 25)


def test_day_points_use_the_last_session():
    instants = [
        datetime(2026, 12, 3, 16, 30, tzinfo=UTC),
        datetime(2026, 12, 4, 8, 5, tzinfo=UTC),
        datetime(2026, 12, 4, 8, 10, tzinfo=UTC),
        datetime(2026, 12, 4, 15, 5, tzinfo=UTC),
    ]
    points = build_points(Period.DAY, NOW, [], instants)
    assert [p.instant for p in points] == [session_ts(date(2026, 12, 4)), *instants[1:3]]
    assert points[1].label == int(instants[1].timestamp()) and points[0].label < points[1].label


def test_day_points_without_intraday_fall_back_to_daily():
    points = build_points(
        Period.DAY, NOW, [date(2026, 12, 2), date(2026, 12, 3), date(2026, 12, 4)], []
    )
    assert [p.label for p in points] == ["2026-12-03", "2026-12-04"]


def test_week_points_every_30_minutes():
    instants = [datetime(2026, 11, 27, 16, 30, tzinfo=UTC)]  # hors fenêtre (> 7 jours)
    instants += [
        datetime(2026, 12, 1, 8, 5, tzinfo=UTC),
        datetime(2026, 12, 1, 8, 25, tzinfo=UTC),
        datetime(2026, 12, 1, 8, 35, tzinfo=UTC),
        datetime(2026, 12, 4, 14, 50, tzinfo=UTC),
    ]
    points = build_points(Period.WEEK, NOW, [], instants)
    assert points[0].instant == session_ts(date(2026, 12, 1))  # clôture du lundi 30
    assert [p.instant for p in points[1:]] == [
        datetime(2026, 12, 1, 8, 30, tzinfo=UTC),
        datetime(2026, 12, 1, 9, 0, tzinfo=UTC),
        datetime(2026, 12, 4, 14, 50, tzinfo=UTC),  # pas de point dans le futur
    ]


def test_month_points_start_from_the_last_session_before():
    days = [date(2026, 11, 2), date(2026, 11, 3), date(2026, 11, 4), date(2026, 12, 4)]
    points = build_points(Period.MONTH, NOW, days, [])
    assert [p.label for p in points] == ["2026-11-03", "2026-11-04", "2026-12-04"]


def test_long_periods_keep_one_point_per_week():
    days = [date(2026, 11, d) for d in (23, 24, 25, 26, 27, 30)] + [date(2026, 12, 1)]
    points = build_points(Period.THREE_YEARS, NOW, days, [])
    assert [p.label for p in points] == ["2023-12-03", "2026-11-27", "2026-12-01"]
    # un jour de transaction garde son point (rendement exact)
    with_flow = build_points(Period.THREE_YEARS, NOW, days, [], flow_dates=[date(2026, 11, 24)])
    assert [p.label for p in with_flow][1:] == [
        "2026-11-23",  # la veille : valorisation juste avant le flux
        "2026-11-24",
        "2026-11-27",
        "2026-12-01",
    ]


def test_weekly_and_daily_returns_agree_with_flows():
    """Achat un mardi, vente le mercredi : avec les points du jour et de la veille de chaque
    flux, l'hebdo donne la même perf que le quotidien ; sans, elle serait fausse."""
    days = [FRI, MON, TUE, WED]
    trades = [
        trade(TradeKind.OPENING, at(FRI, 9), 10, "1000"),
        trade(TradeKind.BUY, at(TUE, 10), 10, "1100"),
        trade(TradeKind.SELL, at(WED, 15), 5, "450"),
    ]
    prices = closes(FRI=100, MON=120, TUE=110, WED=90)
    daily = run(daily_points(*days), trades, prices)
    weekly = run(daily_points(FRI, MON, TUE, WED), trades, prices)
    naive = run(daily_points(FRI, WED), trades, prices)
    assert naive.return_pct != pytest.approx(daily.return_pct)
    assert weekly.return_pct == pytest.approx(daily.return_pct)
    assert weekly.gain_eur == pytest.approx(daily.gain_eur)
