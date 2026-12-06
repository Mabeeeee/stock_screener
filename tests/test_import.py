"""Import des avis Fortuneo : lecture (avis synthétiques), aperçu, validation, routes."""

import base64
from datetime import UTC, date, datetime
from decimal import Decimal as D

import fortuneo_samples as S
import pytest
from fastapi.testclient import TestClient
from price_fakes import add_instrument
from sqlmodel import select
from test_referential import FakeOnline

from stock_screener.api import create_app
from stock_screener.db.models import Account, Instrument, Listing, Trade, Ttf
from stock_screener.domain.enums import AccountKind, InstrumentKind, Source, TradeKind
from stock_screener.importers import fortuneo
from stock_screener.importers.fortuneo import AvisKind, french_number, parse_text
from stock_screener.importers.service import Decision, LineOutcome, LineStatus, commit, preview
from stock_screener.referential.online import OnlineCandidate

# --- Lecture ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "value"),
    [("1 175,40", "1175.40"), ("0,0148", "0.0148"), ("31\u00a0250", "31250"), ("4", "4")],
)
def test_french_numbers(text, value):
    assert french_number(text) == D(value)


def test_detects_the_avis_kind():
    assert fortuneo.detect(S.TWO_PAGES) is AvisKind.OPERATIONS
    assert fortuneo.detect(S.EL_TTF) is AvisKind.TTF
    assert fortuneo.detect(S.UNKNOWN) is AvisKind.UNKNOWN
    assert parse_text(S.UNKNOWN).problems == [
        "Type d'avis non reconnu (ni opérations, ni TTF) : ignoré"
    ]


def test_operations_over_two_pages():
    avis = parse_text(S.TWO_PAGES)
    assert avis.account_number == S.ACCOUNT and avis.account_kind is AccountKind.PEA
    assert avis.problems == []
    el, asml, asml_page2 = avis.operations
    assert (el.isin, el.kind, el.quantity, el.price) == (S.EL[1], TradeKind.BUY, 6, D("175.10"))
    assert (el.gross_eur, el.fees_eur, el.net_eur) == (D("1050.60"), D("3.68"), D("1054.28"))
    assert el.executed_at == datetime(2026, 11, 20, 15, 49, 47, tzinfo=UTC)  # Paris → UTC
    assert el.problems == []
    assert asml.kind is TradeKind.SELL and asml.venue == "EURONEXT AMSTERDAM"
    # La valeur n'est pas répétée en haut de la 2ᵉ page : elle continue
    assert (asml_page2.isin, asml_page2.reference) == (S.ASML[1], "00F0000000020101")
    assert asml_page2.net_eur == D("2331.81") and asml_page2.problems == []


def test_ttf_avis():
    avis = parse_text(S.EL_TTF)
    (t,) = avis.ttfs
    assert (t.isin, t.trade_date, t.quantity) == (S.EL[1], date(2026, 11, 20), 6)
    assert (t.base_eur, t.rate, t.amount_eur, t.problems) == (
        D("1050.60"), D("0.004"), D("4.20"), []
    )  # fmt: skip


def test_fractional_execution_and_venue():
    (op,) = parse_text(S.SIVERS_FRANKFURT).operations
    assert op.quantity == 3000 and op.execution == "Exécution fractionnée"
    assert fortuneo.venue_mic(op.venue) == "XFRA" and op.problems == []


def test_foreign_currency():
    avis = parse_text(S.APPLE_USD)
    (op,) = avis.operations
    assert avis.account_kind is AccountKind.CTO
    assert (op.currency, op.fx_rate, op.problems) == ("USD", D("1.08"), [])


def test_incoherent_and_truncated_operations_are_flagged():
    (bad,) = parse_text(S.INCOHERENT).operations
    assert bad.problems == ["Quantité x cours = 1050.60 €, montant brut 1060.60 €"]
    (cut,) = parse_text(S.TRUNCATED).operations
    assert cut.net_eur is None and "montant net" in cut.problems[0]


# --- Aperçu et validation --------------------------------------------------------------


def pdfs(*texts):
    return [(f"Ereleve ({i}).pdf", t.encode()) for i, t in enumerate(texts, 1)]


@pytest.fixture(autouse=True)
def text_instead_of_pdf(monkeypatch):
    """Les « PDF » des tests sont les textes synthétiques eux-mêmes."""
    monkeypatch.setattr(fortuneo, "extract_text", lambda data: data.decode())


@pytest.fixture
def known(session):
    """EL et ASML au référentiel avec leur ISIN ; ASML cotée aussi à Amsterdam."""
    el, _ = add_instrument(session, "EssilorLuxottica", "EL.PA")
    asml, _ = add_instrument(session, "ASML Holding", "ASML.AS", mic="XAMS")
    el.isin, asml.isin = S.EL[1], S.ASML[1]
    session.commit()
    return el, asml


def by_id(result):
    return {line.id: line for line in result.lines}


def test_preview_writes_nothing(session, known):
    result = preview(session, pdfs(S.TWO_PAGES, S.EL_TTF, S.UNKNOWN), FakeOnline())
    assert [f.kind for f in result.files] == [AvisKind.OPERATIONS, AvisKind.TTF, AvisKind.UNKNOWN]
    assert [(a.number, a.kind) for a in result.new_accounts] == [(S.ACCOUNT, AccountKind.PEA)]
    # Triées par date puis heure
    assert [line.id for line in result.lines] == [
        f"ttf:{S.ACCOUNT}:{S.EL[1]}:2026-11-20",
        "op:00F0000000020101",
        "op:00F0000000030101",
        "op:00F0000000010101",
    ]
    assert {line.status for line in result.lines} == {LineStatus.NEW}
    assert session.exec(select(Trade)).all() == [] and session.exec(select(Account)).all() == []


def test_commit_creates_account_trades_and_ttf(session, known):
    el, _ = known
    item = preview(session, pdfs(S.TWO_PAGES, S.EL_TTF), FakeOnline())
    result = commit(session, item, {}, FakeOnline())
    assert (result.trades, result.ttfs, result.accounts_created) == (3, 1, [S.ACCOUNT])
    assert {r.outcome for r in result.lines} == {LineOutcome.IMPORTED}
    sale = by_id(result)["op:00F0000000020101"]
    assert "historique incomplet" in sale.messages[0]  # ASML vendue sans achat connu

    account = session.exec(select(Account)).one()
    assert account.kind is AccountKind.PEA
    trades = session.exec(select(Trade).order_by(Trade.executed_at)).all()
    assert [t.source_ref for t in trades] == [
        "00F0000000020101", "00F0000000030101", "00F0000000010101"
    ]  # fmt: skip
    assert all(t.source is Source.FORTUNEO_PDF and t.time_known for t in trades)
    amsterdam = session.exec(select(Listing).where(Listing.mic == "XAMS")).one()
    assert trades[0].listing_id == amsterdam.id  # place d'exécution retenue
    buy = trades[2]
    assert (buy.net_eur, buy.fees_eur, buy.instrument_id) == (D("1054.28"), D("3.68"), el.id)
    ttf = session.exec(select(Ttf)).one()
    assert (ttf.instrument_id, ttf.amount_eur, ttf.source) == (
        el.id,
        D("4.20"),
        Source.FORTUNEO_PDF,
    )


def test_reimport_is_detected(session, known):
    commit(session, preview(session, pdfs(S.TWO_PAGES, S.EL_TTF), None), {}, None)
    again = preview(session, pdfs(S.TWO_PAGES, S.EL_TTF), None)
    assert {line.status for line in again.lines} == {LineStatus.DUPLICATE}
    assert again.new_accounts == []
    result = commit(session, again, {}, None)
    assert (result.trades, result.ttfs) == (0, 0)


def test_same_avis_dropped_twice(session, known):
    result = preview(session, pdfs(S.EL_TTF, S.EL_TTF), None)
    assert [line.status for line in result.lines] == [LineStatus.NEW, LineStatus.DUPLICATE]


def test_ttf_without_buy_is_only_a_warning(session, known):
    (line,) = preview(session, pdfs(S.EL_TTF), None).lines
    assert line.status is LineStatus.NEW and "Aucun achat" in line.warnings[0]


def test_check_line_is_blocked_unless_forced(session, known):
    item = preview(session, pdfs(S.INCOHERENT), None)
    (line,) = item.lines
    assert line.status is LineStatus.CHECK
    blocked = commit(session, item, {}, None)
    assert blocked.trades == 0 and "À vérifier" in blocked.lines[0].messages[0]

    item = preview(session, pdfs(S.INCOHERENT), None)
    forced = commit(session, item, {line.id: Decision(force=True)}, None)
    assert forced.trades == 1
    assert session.exec(select(Trade)).one().gross_eur == D("1060.60")  # l'avis fait foi


def test_truncated_line_is_never_imported(session, known):
    item = preview(session, pdfs(S.TRUNCATED), None)
    (line,) = item.lines
    assert line.status is LineStatus.INVALID
    assert commit(session, item, {line.id: Decision(force=True)}, None).trades == 0


def test_excluded_line(session, known):
    item = preview(session, pdfs(S.EL_TTF), None)
    result = commit(session, item, {item.lines[0].id: Decision(include=False)}, None)
    assert result.ttfs == 0 and result.accounts_created == []  # aucun compte pour rien


SIVERS_STO = OnlineCandidate(
    "SIVE.ST", "Sivers Semiconductors", "STO", "Stockholm", InstrumentKind.STOCK
)
SIVERS_FRA = OnlineCandidate(
    "4SS.F", "Sivers Semiconductors", "FRA", "Frankfurt", InstrumentKind.STOCK
)


def test_unknown_isin_found_on_yahoo(session):
    online = FakeOnline([SIVERS_STO, SIVERS_FRA], currency="SEK")
    item = preview(session, pdfs(S.SIVERS_FRANKFURT), online)
    (line,) = item.lines
    assert online.queries == [S.SIVERS[1]]  # seul l'ISIN part sur Internet
    assert line.status is LineStatus.NEW and len(line.candidates) == 2
    assert line.value.ticker == "4SS.F"  # place d'exécution de l'avis préférée
    assert "ajoutée au référentiel" in line.warnings[0]

    result = commit(session, item, {}, online)
    assert result.instruments_added == ["Sivers Semiconductors (4SS.F)"]
    instrument = session.exec(select(Instrument)).one()
    assert instrument.isin == S.SIVERS[1]  # retenu pour les prochains imports
    trade = session.exec(select(Trade)).one()
    # Titre en SEK acheté en € : le cours et les montants de l'avis sont en euros
    assert (trade.currency, trade.fx_rate, trade.gross_eur) == ("EUR", None, D("676.50"))


def test_unknown_isin_chosen_by_hand(session):
    sivers, _ = add_instrument(session, "Sivers", "SIVE.ST", currency="SEK", mic="XSTO")
    session.commit()
    item = preview(session, pdfs(S.SIVERS_FRANKFURT), FakeOnline([]))
    (line,) = item.lines
    assert line.status is LineStatus.UNKNOWN_VALUE
    assert commit(session, item, {}, None).trades == 0  # pas de valeur, pas d'import

    item = preview(session, pdfs(S.SIVERS_FRANKFURT), FakeOnline([]))
    result = commit(session, item, {line.id: Decision(instrument_id=sivers.id)}, None)
    assert result.trades == 1
    assert session.get(Instrument, sivers.id).isin == S.SIVERS[1]
    assert preview(session, pdfs(S.SIVERS_FRANKFURT), None).lines[0].status is LineStatus.DUPLICATE


def test_online_search_failure_asks_for_a_choice(session):
    class Down(FakeOnline):
        def search(self, query, limit=10):
            raise TimeoutError("délai dépassé")

    (line,) = preview(session, pdfs(S.SIVERS_FRANKFURT), Down()).lines
    assert line.status is LineStatus.UNKNOWN_VALUE and "indisponible" in line.warnings[0]


def test_foreign_currency_trade(session):
    apple, _ = add_instrument(session, "Apple", "AAPL", currency="USD", mic="XNAS")
    apple.isin = S.APPLE[1]
    session.commit()
    item = preview(session, pdfs(S.APPLE_USD), None)
    assert item.new_accounts[0].kind is AccountKind.CTO
    assert commit(session, item, {}, None).trades == 1
    trade = session.exec(select(Trade)).one()
    assert (trade.currency, trade.fx_rate, trade.net_eur) == ("USD", D("1.08"), D("927.93"))


def test_imported_ttf_enters_the_pru(session, known):
    from stock_screener.portfolio.service import portfolio

    commit(session, preview(session, pdfs(S.TWO_PAGES, S.EL_TTF), None), {}, None)
    view = portfolio(session, datetime(2026, 12, 6, 15, tzinfo=UTC))
    el = next(p for p in view.positions if p.name == "EssilorLuxottica")
    assert float(el.pru_eur) == pytest.approx((1054.28 + 4.20) / 6)


# --- Routes ----------------------------------------------------------------------------


class SpyRefresher:
    def __init__(self):
        self.triggered = 0

    def trigger(self):
        self.triggered += 1


def b64(text):
    return base64.b64encode(text.encode()).decode()


def test_routes(engine, known):
    spy = SpyRefresher()
    http = TestClient(create_app(engine=engine, online_search=FakeOnline(), refresher=spy))
    files = [{"name": "Ereleve (1).pdf", "content_base64": b64(S.INCOHERENT)},
             {"name": "Ereleve (2).pdf", "content_base64": b64(S.EL_TTF)}]  # fmt: skip
    body = http.post("/api/imports/preview", json={"files": files}).json()
    statuses = {line["id"]: line["status"] for line in body["lines"]}
    assert sorted(statuses.values()) == ["CHECK", "NEW"]
    assert body["new_accounts"] == [{"number": S.ACCOUNT, "kind": "PEA"}]

    check_id = next(k for k, v in statuses.items() if v == "CHECK")
    done = http.post(
        f"/api/imports/{body['id']}/commit", json={"decisions": {check_id: {"force": True}}}
    ).json()
    assert (done["trades"], done["ttfs"]) == (1, 1) and spy.triggered == 1
    assert http.post(f"/api/imports/{body['id']}/commit", json={}).status_code == 404  # consommé

    bad = [{"name": "x.pdf", "content_base64": "pas du base64 !"}]
    assert http.post("/api/imports/preview", json={"files": bad}).status_code == 422
    assert http.post("/api/imports/preview", json={"files": []}).status_code == 422
