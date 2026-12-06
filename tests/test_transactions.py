"""Comptes et journal : saisie manuelle (service et routes)."""

from datetime import UTC, date, datetime
from decimal import Decimal as D

import pytest
from fastapi.testclient import TestClient
from price_fakes import add_instrument

from stock_screener.api import create_app
from stock_screener.domain.enums import AccountKind, Source, TradeKind
from stock_screener.domain.positions import PARIS
from stock_screener.transactions import service
from stock_screener.transactions.service import TransactionError

NOW = datetime(2026, 12, 6, 15, 0, tzinfo=UTC)


@pytest.fixture
def values(session):
    """EL.PA (EUR), NVDA (USD), une valeur cotée à Londres (GBp), une sans cotation."""
    el, _ = add_instrument(session, "ESSILORLUXOTTICA", "EL.PA")
    nvda, _ = add_instrument(session, "NVIDIA", "NVDA", currency="USD", mic="XNAS")
    shel, _ = add_instrument(session, "SHELL", "SHEL.L", currency="GBp", mic="XLON")
    bare, _ = add_instrument(session, "SANS COTATION", "X.PA", is_pricing=False)
    session.commit()
    return el, nvda, shel, bare


@pytest.fixture
def pea(session):
    return service.create_account(session, "00012345", AccountKind.PEA)


# --- Comptes ---------------------------------------------------------------------------


def test_accounts(session, pea):
    assert pea.label == "PEA" and pea.broker == "fortuneo"
    with pytest.raises(TransactionError, match="existe déjà"):
        service.create_account(session, " 00012345 ", AccountKind.CTO)
    with pytest.raises(TransactionError, match="obligatoire"):
        service.create_account(session, "  ", AccountKind.CTO)
    cto = service.create_account(session, "999", AccountKind.CTO, "Compte-titres")
    assert [a.number for a in service.list_accounts(session)] == ["00012345", "999"]
    assert service.find_account(session, "999").id == cto.id


# --- Ouverture -------------------------------------------------------------------------


def test_opening_with_a_date(session, pea, values):
    el, *_ = values
    written = service.create_opening(
        session, pea.id, el.id, D(15), D("182.5"), date(2024, 3, 1), now=NOW
    )
    t = written.trade
    assert t.kind is TradeKind.OPENING and t.source is Source.MANUAL
    assert t.executed_at == datetime(2024, 3, 1, tzinfo=PARIS)  # 00:00 heure de Paris
    assert not t.time_known and t.date_known
    assert t.net_eur == t.gross_eur == D("2737.50") and t.currency == "EUR"


def test_opening_without_a_date_enters_now(session, pea, values):
    el, *_ = values
    t = service.create_opening(session, pea.id, el.id, D(3), D("100.004"), now=NOW).trade
    assert t.executed_at == NOW and not t.date_known
    assert t.net_eur == D("300.01")  # arrondi au centime


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        (dict(quantity=D(0)), "Quantité"),
        (dict(pru_eur=D(-1)), "PRU"),
        (dict(opened_on=date(2027, 1, 1)), "futur"),
        (dict(instrument_id=9999), "inconnue"),
        (dict(account_id=9999), "Compte"),
    ],
)
def test_opening_is_validated(session, pea, values, kwargs, message):
    el, *_ = values
    args = dict(
        account_id=pea.id, instrument_id=el.id, quantity=D(1), pru_eur=D(10), opened_on=None
    )
    args.update(kwargs)
    with pytest.raises(TransactionError, match=message):
        service.create_opening(session, **args, now=NOW)


def test_value_without_pricing_listing_is_refused(session, pea, values):
    *_, bare = values
    with pytest.raises(TransactionError, match="cotation de référence"):
        service.create_opening(session, pea.id, bare.id, D(1), D(10), now=NOW)


# --- Achats et ventes ------------------------------------------------------------------


def test_buy_in_euros_matches_the_fortuneo_avis(session, pea, values):
    """Avis réel : 6 EL à 175,10 €, courtage 3,68 € → net 1 054,28 €."""
    el, *_ = values
    when = datetime(2026, 11, 20, 16, 49, 47, tzinfo=PARIS)
    written = service.create_trade(
        session, pea.id, el.id, TradeKind.BUY, when, D(6), D("175.10"), D("3.68")
    )
    t = written.trade
    assert (t.gross_eur, t.net_eur, t.fx_rate) == (D("1050.60"), D("1054.28"), None)
    assert written.warnings == []


def test_buy_in_dollars_needs_a_rate(session, pea, values):
    _, nvda, *_ = values
    when = datetime(2026, 11, 20, 19, 40, tzinfo=PARIS)
    with pytest.raises(TransactionError, match="Taux de change"):
        service.create_trade(session, pea.id, nvda.id, TradeKind.BUY, when, D(10), D(100))
    t = service.create_trade(
        session, pea.id, nvda.id, TradeKind.BUY, when, D(10), D(100), D(2), fx_rate=D("1.08")
    ).trade
    assert t.currency == "USD" and t.gross_eur == D("925.93") and t.net_eur == D("927.93")


def test_pence_are_divided(session, pea, values):
    *_, shel, _ = values
    t = service.create_trade(
        session, pea.id, shel.id, TradeKind.BUY, NOW, D(100), D(2500), fx_rate=D("0.85")
    ).trade
    assert t.gross_eur == D("2941.18")  # 100 x 25,00 £ = 2 500 £, / 0,85


def test_avis_amount_prevails_with_a_warning(session, pea, values):
    el, *_ = values
    written = service.create_trade(
        session, pea.id, el.id, TradeKind.BUY, NOW, D(6), D("175.10"), D("3.68"), net_eur=D("1060")
    )
    assert written.trade.net_eur == D("1060")
    assert "fait foi" in written.warnings[0]


def test_sale_of_more_than_held_is_flagged_not_refused(session, pea, values):
    el, *_ = values
    service.create_opening(session, pea.id, el.id, D(5), D(100), date(2026, 1, 5), now=NOW)
    written = service.create_trade(session, pea.id, el.id, TradeKind.SELL, NOW, D(8), D(120), D(2))
    assert written.trade.net_eur == D(958)  # brut 960 - frais 2
    assert "8 titres pour 5 détenus" in written.warnings[0]
    ok = service.create_trade(session, pea.id, el.id, TradeKind.SELL, NOW, D(1), D(120))
    assert ok.warnings == []  # 5 détenus avant la vente précédente... et toujours avant NOW


def test_list_delete_and_note(session, pea, values):
    el, *_ = values
    old = service.create_opening(session, pea.id, el.id, D(1), D(10), date(2025, 1, 2), now=NOW)
    new = service.create_trade(session, pea.id, el.id, TradeKind.BUY, NOW, D(1), D(12))
    assert [t.id for t in service.list_trades(session)] == [new.trade.id, old.trade.id]
    assert service.update_note(session, old.trade.id, "reprise PEA").note == "reprise PEA"
    service.delete_trade(session, new.trade.id)
    assert [t.id for t in service.list_trades(session, instrument_id=el.id)] == [old.trade.id]
    with pytest.raises(TransactionError):
        service.delete_trade(session, 9999)


# --- Routes ----------------------------------------------------------------------------


class SpyRefresher:
    def __init__(self):
        self.triggered = 0

    def trigger(self):
        self.triggered += 1

    def state(self):  # pour /api/status
        from stock_screener.prices.refresher import RefreshState

        return RefreshState(pending=False)


@pytest.fixture
def client(engine, values):
    spy = SpyRefresher()
    app = create_app(engine=engine, refresher=spy, clock=lambda: NOW)
    return TestClient(app), spy


def test_routes(client, values):
    http, spy = client
    el, nvda, *_ = values
    account = http.post("/api/accounts", json={"number": "123", "kind": "PEA"})
    assert account.status_code == 201
    account_id = account.json()["id"]
    assert http.post("/api/accounts", json={"number": "123", "kind": "PEA"}).status_code == 422
    assert http.get("/api/accounts").json()[0]["label"] == "PEA"

    opening = http.post(
        "/api/transactions/opening",
        json={
            "account_id": account_id,
            "instrument_id": el.id,
            "quantity": "6",
            "pru_eur": "176.41",
        },
    )
    assert opening.status_code == 201 and spy.triggered == 1
    body = opening.json()["trade"]
    assert body["net_eur"] == "1058.46" and body["date_known"] is False
    assert body["instrument_name"] == "ESSILORLUXOTTICA"

    sale = http.post(
        "/api/transactions",
        json={
            "account_id": account_id,
            "instrument_id": nvda.id,
            "kind": "SELL",
            "executed_at": "2026-12-04T15:48:00+01:00",
            "quantity": "11",
            "price": "75.5",
            "fees_eur": "1.5",
            "fx_rate": "1.05",
        },
    )
    assert sale.status_code == 201
    assert "historique incomplet" in sale.json()["warnings"][0]

    bad = http.post(
        "/api/transactions",
        json={
            "account_id": account_id,
            "instrument_id": nvda.id,
            "kind": "BUY",
            "executed_at": "2026-12-04T15:48:00+01:00",
            "quantity": "1",
            "price": "10",
        },
    )
    assert bad.status_code == 422 and "Taux de change" in bad.json()["detail"]
    assert (
        http.post("/api/transactions/opening", json={"account_id": account_id}).status_code == 422
    )

    journal = http.get("/api/transactions").json()
    assert [t["kind"] for t in journal] == ["OPENING", "SELL"]  # ouverture saisie maintenant
    trade_id = journal[1]["id"]
    assert (
        http.patch(f"/api/transactions/{trade_id}", json={"note": "test"}).json()["note"] == "test"
    )
    assert http.delete(f"/api/transactions/{trade_id}").status_code == 204
    assert http.delete(f"/api/transactions/{trade_id}").status_code == 404
