"""Poches : composition, cartes, détail, routes.

Base du conftest : EL.PA détenue (1 titre, coût 100 €), NVDA dans la poche « IA » sans être
détenue, une valeur détenue sans ticker (comptée à son coût, 100 €).
"""

from datetime import timedelta
from decimal import Decimal as D

import pytest
from fastapi.testclient import TestClient
from price_fakes import NOW, add_instrument
from sqlmodel import select

from stock_screener.api import create_app
from stock_screener.db.models import Instrument, Pocket, PocketMember, Trade
from stock_screener.domain.enums import TradeKind
from stock_screener.domain.performance import Period
from stock_screener.pockets import service
from stock_screener.pockets.service import PocketError, _downsample
from stock_screener.portfolio import service as portfolio_service
from stock_screener.portfolio.service import SparkRange
from stock_screener.prices import service as prices
from stock_screener.transactions import service as journal


@pytest.fixture
def synced(session, portfolio, provider):
    prices.sync_tracked(session, provider, now=NOW)
    el_listing, nvda_listing, orphan = portfolio
    return el_listing.instrument_id, nvda_listing.instrument_id, orphan.id


def ia(session) -> Pocket:
    return session.exec(select(Pocket).where(Pocket.name == "IA")).one()


# --- Composition -----------------------------------------------------------------------


def test_create_and_list(session, synced):
    el, nvda, _ = synced
    pocket = service.create_pocket(session, "  Luxe   & optique ", [el, nvda, el])
    assert pocket.name == "Luxe & optique"  # espaces normalisés
    assert service.member_ids(session, pocket.id) == [el, nvda]  # sans doublon
    assert [p.name for p in service.list_pockets(session)] == ["IA", "Luxe & optique"]


@pytest.mark.parametrize(
    ("name", "ids", "message"),
    [
        ("ia", "el", "existe déjà"),  # sans tenir compte des majuscules
        ("   ", "el", "obligatoire"),
        ("x" * 61, "el", "trop long"),
        ("Vide", None, "au moins une valeur"),
        ("Inconnue", 9999, "inconnue"),
    ],
)
def test_create_is_validated(session, synced, name, ids, message):
    el, *_ = synced
    values = [] if ids is None else [el if ids == "el" else ids]
    with pytest.raises(PocketError, match=message):
        service.create_pocket(session, name, values)


def test_value_without_pricing_listing_is_refused(session, synced):
    bare, _ = add_instrument(session, "SANS COTATION", "X.PA", is_pricing=False)
    session.commit()
    with pytest.raises(PocketError, match="cotation de référence"):
        service.create_pocket(session, "Test", [bare.id])


def test_update_replaces_members(session, synced):
    el, nvda, orphan = synced
    pocket = ia(session)
    service.update_pocket(session, pocket.id, "IA générative", [el, orphan])
    assert pocket.name == "IA générative"
    assert sorted(service.member_ids(session, pocket.id)) == sorted([el, orphan])
    service.update_pocket(session, pocket.id, "ia générative", [nvda])  # même poche : permis
    other = service.create_pocket(session, "Autre", [el])
    with pytest.raises(PocketError, match="existe déjà"):
        service.update_pocket(session, other.id, "IA GÉNÉRATIVE", [el])


def test_add_member_is_idempotent(session, synced):
    el, nvda, _ = synced
    pocket = ia(session)
    service.add_member(session, pocket.id, el)
    service.add_member(session, pocket.id, el)
    assert sorted(service.member_ids(session, pocket.id)) == sorted([el, nvda])


def test_delete_keeps_transactions(session, synced):
    el, *_ = synced
    pocket = service.create_pocket(session, "Éphémère", [el])
    trades = len(session.exec(select(Trade)).all())
    service.delete_pocket(session, pocket.id)
    assert session.get(Pocket, pocket.id) is None
    assert session.exec(select(PocketMember).where(PocketMember.pocket_id == pocket.id)).all() == []
    assert len(session.exec(select(Trade)).all()) == trades
    assert session.get(Instrument, el) is not None
    with pytest.raises(PocketError, match="inconnue"):
        service.delete_pocket(session, pocket.id)


# --- Chiffres --------------------------------------------------------------------------


def test_detail_held_and_followed_values(session, synced):
    el, nvda, _ = synced
    pocket = service.create_pocket(session, "Mixte", [el, nvda])
    d = service.detail(session, pocket.id, now=NOW)
    el_value = portfolio_service.portfolio(session, NOW, {el}).summary.value_eur

    assert [p.instrument_id for p in d.positions] == [el]
    assert d.positions[0].weight == 1  # 100 % de la poche
    assert d.summary.value_eur == pytest.approx(el_value)  # NVDA suivie : hors totaux
    assert d.portfolio_weight == pytest.approx(el_value / (el_value + 100))  # + valeur sans cours
    (watch,) = d.watch
    quote = prices.latest_quote(session, watch.listing_id, NOW)
    assert (watch.instrument_id, watch.sold, watch.currency) == (nvda, False, "USD")
    assert watch.price == quote.price and watch.day_change_pct == quote.change_pct


def test_value_in_two_pockets_counts_in_both(session, synced):
    el, _nvda, orphan = synced
    a = service.create_pocket(session, "A", [el])
    b = service.create_pocket(session, "B", [el, orphan])
    va = service.detail(session, a.id, now=NOW).summary.value_eur
    vb = service.detail(session, b.id, now=NOW).summary.value_eur
    assert vb == pytest.approx(va + 100)  # EL entière dans les deux


def test_sold_value_stays_with_its_history(session, synced):
    el, _nvda, _ = synced
    pocket = service.create_pocket(session, "Vendue", [el])
    account_id = session.exec(select(Trade.account_id)).first()
    journal.create_trade(
        session, account_id, el, TradeKind.SELL, NOW - timedelta(hours=1), D(1), D(130)
    )
    d = service.detail(session, pocket.id, now=NOW)
    assert d.positions == [] and d.summary.value_eur == 0
    assert d.summary.realized_eur == D(30)  # vendue 130 €, coût 100 €
    (watch,) = d.watch
    assert watch.instrument_id == el and watch.sold
    (card,) = [c for c in service.cards(session, Period.MONTH, now=NOW) if c.id == pocket.id]
    assert card.held == 0 and card.return_pct is not None  # la courbe garde l'historique


def test_cards(session, synced):
    el, _nvda, _ = synced
    service.create_pocket(session, "Optique", [el])
    ia_card, optique = service.cards(session, Period.MONTH, now=NOW)
    assert (ia_card.name, ia_card.count, ia_card.held) == ("IA", 1, 0)
    assert ia_card.return_pct is None and ia_card.spark == [] and ia_card.value_eur == 0
    whole = portfolio_service.performance(session, Period.MONTH, {el}, now=NOW)
    assert (optique.count, optique.held) == (1, 1)
    assert optique.return_pct == pytest.approx(whole.return_pct)
    assert optique.gain_eur == pytest.approx(whole.gain_eur)
    assert optique.spark[-1] == pytest.approx(whole.return_pct)
    assert len(optique.spark) <= service.SPARK_POINTS


def test_downsample_keeps_both_ends():
    values = list(range(200))
    small = _downsample(values, 60)
    assert len(small) == 60 and small[0] == 0 and small[-1] == 199
    assert _downsample([1, 2, 3], 60) == [1, 2, 3]


def test_sparklines_of_followed_values(session, synced):
    _el, nvda, _ = synced
    held_only = portfolio_service.sparklines(session, SparkRange.MONTH, now=NOW)
    pocket = portfolio_service.sparklines(session, SparkRange.MONTH, now=NOW, instrument_ids={nvda})
    assert nvda not in held_only and len(pocket[nvda]) > 10


# --- Routes ----------------------------------------------------------------------------


class SpyRefresher:
    def __init__(self):
        self.triggered = 0

    def trigger(self):
        self.triggered += 1


@pytest.fixture
def client(engine, synced):
    spy = SpyRefresher()
    return TestClient(create_app(engine=engine, clock=lambda: NOW, refresher=spy)), spy


def test_routes(client, synced):
    http, spy = client
    el, nvda, orphan = synced
    created = http.post("/api/pockets", json={"name": "Optique", "instrument_ids": [el]})
    assert created.status_code == 201 and spy.triggered == 1
    pocket_id = created.json()["id"]
    dup = http.post("/api/pockets", json={"name": "optique", "instrument_ids": [el]})
    assert dup.status_code == 422 and "existe déjà" in dup.json()["detail"]

    names = http.get("/api/pocket-names").json()
    assert names == [{"id": names[0]["id"], "name": "IA"}, {"id": pocket_id, "name": "Optique"}]
    cards = http.get("/api/pockets", params={"period": "3M"}).json()
    assert [c["name"] for c in cards] == ["IA", "Optique"]
    assert {"count", "held", "value_eur", "gain_eur", "return_pct", "spark"} <= set(cards[1])
    assert http.get("/api/pockets", params={"period": "2Y"}).status_code == 422

    assert (
        http.post(f"/api/pockets/{pocket_id}/members", json={"instrument_id": nvda}).status_code
        == 204
    )
    detail = http.get(f"/api/pockets/{pocket_id}").json()
    assert [p["instrument_id"] for p in detail["positions"]] == [el]
    assert [w["instrument_id"] for w in detail["watch"]] == [nvda]
    assert isinstance(detail["summary"]["realized_eur"], str)

    updated = http.put(
        f"/api/pockets/{pocket_id}", json={"name": "Lunettes", "instrument_ids": [orphan]}
    )
    assert updated.json() == {"id": pocket_id, "name": "Lunettes", "instrument_ids": [orphan]}
    assert (
        http.put("/api/pockets/999", json={"name": "x", "instrument_ids": [el]}).status_code == 404
    )
    assert (
        http.put(f"/api/pockets/{pocket_id}", json={"name": "x", "instrument_ids": []}).status_code
        == 422
    )

    sparks = http.get(
        "/api/portfolio/sparklines", params={"range": "month", "instrument_ids": str(nvda)}
    ).json()
    assert list(sparks) == [str(nvda)]

    assert http.delete(f"/api/pockets/{pocket_id}").status_code == 204
    assert http.get(f"/api/pockets/{pocket_id}").status_code == 404
    assert http.delete(f"/api/pockets/{pocket_id}").status_code == 404
