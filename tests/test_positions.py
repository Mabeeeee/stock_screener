from datetime import date, datetime
from decimal import Decimal as D

import pytest

from stock_screener.domain.enums import TradeKind
from stock_screener.domain.positions import (
    PARIS,
    AnomalyKind,
    TradeEvent,
    TtfEvent,
    compute_positions,
    paris_start_of_day,
)

ESSILOR, NEBIUS = 1, 2


def at(day: str, hm: str = "12:00") -> datetime:
    return datetime.fromisoformat(f"{day}T{hm}").replace(tzinfo=PARIS)


def trade(id, kind, when, qty, net, instrument=ESSILOR, ref=None):
    return TradeEvent(id, instrument, kind, when, D(str(qty)), D(str(net)), ref)


def test_essilor_buy_with_ttf():
    """Cas réel : achat de 6 EssilorLuxottica le 20/11, TTF de 4,20 € reçue à part."""
    trades = [trade(1, TradeKind.BUY, at("2026-11-20", "16:49:47"), 6, "1054.28")]
    ttfs = [TtfEvent(ESSILOR, date(2026, 11, 20), D("4.20"))]
    pos = compute_positions(trades, ttfs)[ESSILOR]
    assert pos.quantity == 6
    assert pos.cost_eur == D("1058.48")
    assert round(pos.pru, 2) == D("176.41")
    assert pos.anomalies == []


def test_nebius_sell_then_rebuy_same_day_order_matters():
    """Cas réel : vente de 11 à 15:48 puis rachat de 9 à 19:40, reçus dans le désordre."""
    opening = trade(1, TradeKind.OPENING, paris_start_of_day(date(2026, 1, 5)), 11, 770, NEBIUS)
    sell = trade(2, TradeKind.SELL, at("2026-11-25", "15:48:01"), 11, "779.91", NEBIUS)
    rebuy = trade(3, TradeKind.BUY, at("2026-11-25", "19:40:00"), 9, "691.13", NEBIUS)

    pos = compute_positions([rebuy, sell, opening])[NEBIUS]

    assert pos.realized_pnl_eur == D("9.91")  # 779,91 - 11 x 70
    assert pos.quantity == 9
    assert pos.cost_eur == D("691.13")  # PRU neuf après le solde à zéro
    assert round(pos.pru, 4) == D("76.7922")


def test_sell_keeps_pru_and_realizes_gain():
    trades = [
        trade(1, TradeKind.BUY, at("2026-01-02"), 10, 1000),
        trade(2, TradeKind.BUY, at("2026-02-02"), 10, 1300),
        trade(3, TradeKind.SELL, at("2026-03-02"), 5, 700),
    ]
    pos = compute_positions(trades)[ESSILOR]
    assert pos.pru == D(115)
    assert pos.quantity == 15
    assert pos.cost_eur == D(1725)
    assert pos.realized_pnl_eur == D(125)  # 700 - 5 x 115


def test_full_exit_then_rebuy_resets_pru():
    trades = [
        trade(1, TradeKind.BUY, at("2026-01-02"), 3, 300),
        trade(2, TradeKind.SELL, at("2026-01-03"), 3, 360),
        trade(3, TradeKind.BUY, at("2026-01-04"), 2, 500),
    ]
    pos = compute_positions(trades)[ESSILOR]
    assert pos.pru == D(250)
    assert pos.realized_pnl_eur == D(60)


def test_closed_position_is_kept_with_realized_pnl():
    trades = [
        trade(1, TradeKind.BUY, at("2026-01-02"), 3, 300),
        trade(2, TradeKind.SELL, at("2026-01-03"), 3, 270),
    ]
    pos = compute_positions(trades)[ESSILOR]
    assert not pos.is_open
    assert pos.pru is None
    assert pos.cost_eur == 0
    assert pos.realized_pnl_eur == D(-30)


def test_uneven_division_leaves_no_residual_cost():
    trades = [
        trade(1, TradeKind.BUY, at("2026-01-02"), 3, 100),
        trade(2, TradeKind.SELL, at("2026-01-03"), 1, 40),
        trade(3, TradeKind.SELL, at("2026-01-04"), 1, 40),
        trade(4, TradeKind.SELL, at("2026-01-05"), 1, 40),
    ]
    pos = compute_positions(trades)[ESSILOR]
    assert pos.cost_eur == 0
    assert pos.realized_pnl_eur == D(20)


def test_opening_without_time_comes_before_same_day_trades():
    day = date(2026, 3, 10)
    trades = [
        trade(2, TradeKind.SELL, at("2026-03-10", "09:05"), 4, 480),
        trade(1, TradeKind.OPENING, paris_start_of_day(day), 4, 400),
    ]
    pos = compute_positions(trades)[ESSILOR]
    assert pos.anomalies == []
    assert pos.realized_pnl_eur == D(80)


def test_same_time_ordered_by_reference():
    when = at("2026-03-10", "09:05")
    trades = [
        trade(1, TradeKind.SELL, when, 1, 120, ref="00F2"),
        trade(2, TradeKind.BUY, when, 1, 100, ref="00F1"),
    ]
    pos = compute_positions(trades)[ESSILOR]
    assert pos.anomalies == []


def test_ttf_split_across_same_day_buys_pro_rata():
    trades = [
        trade(1, TradeKind.BUY, at("2026-05-04", "09:00"), 1, 100),
        trade(2, TradeKind.BUY, at("2026-05-04", "15:00"), 2, 200),
        trade(3, TradeKind.SELL, at("2026-05-04", "17:00"), 1, 150),  # pas touchée par la TTF
    ]
    ttfs = [TtfEvent(ESSILOR, date(2026, 5, 4), D("1"))]
    pos = compute_positions(trades, ttfs)[ESSILOR]
    # coût 301 pour 3 titres ; vente d'1 titre : 301/3 retiré
    assert pos.quantity == 2
    assert pos.cost_eur == D(301) - D(301) / 3
    assert pos.realized_pnl_eur == D(150) - D(301) / 3


def test_ttf_on_other_day_or_instrument_is_ignored_for_allocation():
    trades = [trade(1, TradeKind.BUY, at("2026-05-04"), 1, 100)]
    ttfs = [TtfEvent(NEBIUS, date(2026, 5, 4), D("0.40"))]
    positions = compute_positions(trades, ttfs)
    assert positions[ESSILOR].cost_eur == D(100)
    assert positions[NEBIUS].anomalies[0].kind is AnomalyKind.TTF_WITHOUT_BUY


def test_orphan_ttf_added_to_open_position_and_flagged():
    trades = [trade(1, TradeKind.BUY, at("2026-05-04"), 1, 100)]
    ttfs = [TtfEvent(ESSILOR, date(2026, 5, 6), D("0.40"))]
    pos = compute_positions(trades, ttfs)[ESSILOR]
    assert pos.cost_eur == D("100.40")
    assert [a.kind for a in pos.anomalies] == [AnomalyKind.TTF_WITHOUT_BUY]


def test_oversold_is_flagged_and_does_not_go_negative():
    trades = [
        trade(1, TradeKind.BUY, at("2026-01-02"), 2, 200),
        trade(2, TradeKind.SELL, at("2026-01-03"), 5, 600),
    ]
    pos = compute_positions(trades)[ESSILOR]
    assert pos.is_incomplete
    assert pos.quantity == 0
    assert pos.realized_pnl_eur == D(40)  # 2/5 du produit (240) - 200
    assert pos.anomalies[0].trade_id == 2


def test_as_of_replays_history():
    trades = [
        trade(1, TradeKind.BUY, at("2026-01-02"), 10, 1000),
        trade(2, TradeKind.BUY, at("2026-02-02"), 10, 1300),
    ]
    ttfs = [TtfEvent(ESSILOR, date(2026, 2, 2), D(4))]
    pos = compute_positions(trades, ttfs, as_of=at("2026-01-31"))[ESSILOR]
    assert pos.quantity == 10
    assert pos.pru == D(100)


def test_invalid_events_are_rejected():
    with pytest.raises(ValueError, match="fuseau"):
        trade(1, TradeKind.BUY, datetime(2026, 1, 2, 12, 0), 1, 1)
    with pytest.raises(ValueError, match="quantité"):
        trade(1, TradeKind.BUY, at("2026-01-02"), 0, 1)
