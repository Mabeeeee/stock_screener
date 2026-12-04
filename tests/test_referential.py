import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from stock_screener.api import create_app
from stock_screener.db import open_database
from stock_screener.db.models import Instrument, Listing
from stock_screener.domain.enums import InstrumentKind, ListingSource
from stock_screener.referential import euronext, service
from stock_screener.referential.markets import split_euronext_markets
from stock_screener.referential.normalize import country_of_isin, is_isin, normalize
from stock_screener.referential.online import OnlineCandidate

# Extrait synthétique au format de l'export Euronext (mêmes colonnes, lignes d'information).
CSV = """﻿Name;ISIN;Symbol;Market;Currency;"Open Price";"High Price";"low Price";"last Price"
"European Equities"
"04 Dec 2026"
"All datapoints provided as of end of last active trading day."
ESSILORLUXOTTICA;FR0000121667;EL;"Euronext Paris";EUR;1;1;1;1
ESSILORLUXOTTICA;FR0000121667;1EL;"Euronext Global Equity Market";EUR;1;1;1;1
ESSILORLUXOTTICA;FR0000121667;2EL;"Trading After Hours";EUR;1;1;1;1
"L'OREAL";FR0000120321;OR;"Euronext Paris";EUR;1;1;1;1
"SOCIETE GENERALE";FR0000130809;GLE;"Euronext Paris";EUR;1;1;1;1
ELIS;FR0012435121;ELIS;"Euronext Paris";EUR;1;1;1;1
"ASML HOLDING";NL0010273215;ASML;"Euronext Paris, Amsterdam";EUR;1;1;1;1
2CRSI;FR0013341781;AL2SI;"Euronext Growth Paris";EUR;1;1;1;1
"ISIN FAUX";FR0000000000;BAD;"Euronext Paris";EUR;1;1;1;1
"""

NEBIUS = OnlineCandidate("NBIS", "Nebius Group N.V.", "NMS", "NASDAQ", InstrumentKind.STOCK)
SIVERS = OnlineCandidate(
    "SIVE.ST", "Sivers Semiconductors", "STO", "Stockholm", InstrumentKind.STOCK
)


class FakeOnline:
    def __init__(self, results=(), currency="USD"):
        self.results = list(results)
        self._currency = currency
        self.queries = []

    def search(self, query, limit=10):
        self.queries.append(query)
        return self.results[:limit]

    def currency(self, symbol):
        return self._currency


@pytest.fixture
def engine(tmp_path):
    return open_database(tmp_path / "test.sqlite")


@pytest.fixture
def session(engine):
    with Session(engine) as session:
        yield session


@pytest.fixture
def loaded(session):
    service.refresh_from_euronext(session, euronext.parse(CSV))
    return session


# --- Normalisation -----------------------------------------------------------------------


def test_normalize():
    assert normalize("L'Oréal") == "l oreal"
    assert normalize("  Société   GÉNÉRALE ") == "societe generale"
    assert normalize("AIR FRANCE -KLM") == "air france klm"


@pytest.mark.parametrize("code", ["FR0000121667", "NL0010273215", "US0378331005", "nl0009805522"])
def test_valid_isin(code):
    assert is_isin(code)


@pytest.mark.parametrize("code", ["FR0000121668", "FR000012166", "ESSILOR", "", "FR000012166X"])
def test_invalid_isin(code):
    assert not is_isin(code)


def test_country_of_isin():
    assert country_of_isin("FR0000121667") == "FR"
    assert country_of_isin("XS1234567890") is None
    assert country_of_isin(None) is None


def test_split_markets():
    assert split_euronext_markets("Euronext Paris") == ["Euronext Paris"]
    assert split_euronext_markets("Euronext Growth Paris, Brussels") == [
        "Euronext Growth Paris",
        "Euronext Growth Brussels",
    ]


# --- Lecture du CSV ----------------------------------------------------------------------


def test_parse_keeps_main_markets_and_valid_isins():
    rows = euronext.parse(CSV)
    assert {r.ticker for r in rows} == {"EL.PA", "OR.PA", "GLE.PA", "ELIS.PA", "ASML.PA",
                                        "ASML.AS", "AL2SI.PA"}  # fmt: skip
    asml = [r for r in rows if r.isin == "NL0010273215"]
    assert [(r.market, r.venue.mic) for r in asml] == [
        ("Euronext Paris", "XPAR"),
        ("Euronext Amsterdam", "XAMS"),
    ]


def test_parse_rejects_unknown_format():
    with pytest.raises(euronext.EuronextFormatError):
        euronext.parse("Nom;Code\nfoo;bar\n")
    with pytest.raises(euronext.EuronextFormatError):
        euronext.parse(CSV.split("ESSILOR")[0])  # en-tête seul


# --- Mise à jour du référentiel ----------------------------------------------------------


def test_refresh_creates_then_is_idempotent(session):
    rows = euronext.parse(CSV)
    first = service.refresh_from_euronext(session, rows)
    assert (first.instruments_created, first.listings_created) == (6, 7)
    second = service.refresh_from_euronext(session, rows)
    assert (second.instruments_created, second.instruments_updated) == (0, 0)
    assert (second.listings_created, second.listings_updated) == (0, 0)
    status = service.referential_status(session)
    assert (status.instruments, status.listings) == (6, 7)
    assert status.refreshed_at is not None
    assert not service.needs_refresh(session)


def test_pricing_listing_prefers_home_market(loaded):
    hit = service.search(loaded, "NL0010273215")[0]
    assert hit.ticker == "ASML.AS"  # ISIN néerlandais : Amsterdam plutôt que Paris


def test_refresh_keeps_an_existing_pricing_choice(loaded):
    asml_pa = loaded.exec(select(Listing).where(Listing.ticker == "ASML.PA")).one()
    asml_as = loaded.exec(select(Listing).where(Listing.ticker == "ASML.AS")).one()
    asml_as.is_pricing = False
    loaded.flush()
    asml_pa.is_pricing = True
    loaded.commit()
    service.refresh_from_euronext(loaded, euronext.parse(CSV))
    assert service.search(loaded, "asml")[0].ticker == "ASML.PA"


def test_refresh_gives_isin_to_value_added_from_yahoo(session):
    yahoo_el = OnlineCandidate("EL.PA", "EssilorLuxottica", "PAR", "Paris", InstrumentKind.STOCK)
    added = service.add_from_online(session, yahoo_el, FakeOnline(currency="EUR"))
    assert added.isin is None

    service.refresh_from_euronext(session, euronext.parse(CSV))

    instrument = session.get(Instrument, added.instrument_id)
    assert instrument.isin == "FR0000121667"
    assert instrument.name == "ESSILORLUXOTTICA"
    listing = session.exec(select(Listing).where(Listing.ticker == "EL.PA")).one()
    assert listing.instrument_id == added.instrument_id
    assert listing.source is ListingSource.EURONEXT


def test_ticker_used_by_another_value_is_reported(session):
    other = Instrument(isin="FR0013341781", name="AUTRE", search_name="autre")
    session.add(other)
    session.flush()
    session.add(Listing(instrument_id=other.id, mic="XPAR", ticker="EL.PA", currency="EUR"))
    session.commit()
    result = service.refresh_from_euronext(session, euronext.parse(CSV))
    assert any("EL.PA" in c for c in result.conflicts)


# --- Recherche locale --------------------------------------------------------------------


def names(hits):
    return [h.name for h in hits]


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("essilor", "ESSILORLUXOTTICA"),
        ("loreal", "L'OREAL"),
        ("l'oréal", "L'OREAL"),
        ("générale soc", "SOCIETE GENERALE"),  # mots dans le désordre
        ("FR0000121667", "ESSILORLUXOTTICA"),
        ("gle", "SOCIETE GENERALE"),  # ticker
        ("al2si", "2CRSI"),
    ],
)
def test_search_finds(loaded, query, expected):
    assert names(service.search(loaded, query))[0] == expected


def test_search_ranks_exact_ticker_first(loaded):
    assert names(service.search(loaded, "EL"))[:2] == ["ESSILORLUXOTTICA", "ELIS"]


def test_search_handles_empty_and_wildcards(loaded):
    assert service.search(loaded, "   ") == []
    assert service.search(loaded, "%") == []
    assert service.search(loaded, "_") == []


def test_search_hit_carries_pricing_listing(loaded):
    hit = service.search(loaded, "essilor")[0]
    assert (hit.ticker, hit.mic, hit.market, hit.currency) == (
        "EL.PA",
        "XPAR",
        "Euronext Paris",
        "EUR",
    )


# --- Recherche en ligne ------------------------------------------------------------------


def test_add_from_online_creates_value_and_is_idempotent(session):
    online = FakeOnline([NEBIUS])
    hit = service.add_from_online(session, NEBIUS, online)
    assert (hit.ticker, hit.mic, hit.market, hit.currency) == ("NBIS", "XNAS", "NASDAQ", "USD")
    assert hit.isin is None
    again = service.add_from_online(session, NEBIUS, online)
    assert again.instrument_id == hit.instrument_id
    assert names(service.search(session, "nebius")) == ["Nebius Group N.V."]


def test_online_search_by_isin_keeps_the_isin(session):
    online = FakeOnline([NEBIUS])
    [result] = service.search_online(session, "nl0009805522", online)
    assert result.isin == "NL0009805522"
    assert result.instrument_id is None
    hit = service.add_from_online(session, result.candidate, online, result.isin)
    assert hit.isin == "NL0009805522"
    [again] = service.search_online(session, "NL0009805522", online)
    assert again.instrument_id == hit.instrument_id


def test_online_search_by_name_has_no_isin(session):
    [result] = service.search_online(session, "nebius", FakeOnline([NEBIUS]))
    assert result.isin is None


def test_online_value_with_isin_joins_existing_instrument(loaded):
    """Une autre cotation d'une valeur déjà connue : rattachée à la même valeur."""
    asml_us = OnlineCandidate("ASML", "ASML Holding", "NMS", "NASDAQ", InstrumentKind.STOCK)
    hit = service.add_from_online(loaded, asml_us, FakeOnline(), isin="NL0010273215")
    assert hit.ticker == "ASML.AS"  # la cotation de référence ne change pas
    tickers = loaded.exec(select(Listing.ticker).where(Listing.instrument_id == hit.instrument_id))
    assert set(tickers) == {"ASML.AS", "ASML.PA", "ASML"}


def test_unknown_exchange_and_currency(session):
    odd = OnlineCandidate("XYZ.KS", "Korea Co", "KSC", "KSE", InstrumentKind.STOCK)
    hit = service.add_from_online(session, odd, FakeOnline(currency="KRW"))
    assert hit.mic == "YH:KSC"
    with pytest.raises(service.UnknownCurrencyError):
        service.add_from_online(session, SIVERS, FakeOnline(currency=None))
    assert service.search(session, "sivers") == []  # rien n'a été enregistré


# --- API ---------------------------------------------------------------------------------


@pytest.fixture
def client(engine):
    online = FakeOnline([NEBIUS])
    app = create_app(engine=engine, online_search=online, fetch_euronext=lambda: CSV)
    return TestClient(app)


def test_api_refresh_then_search(client):
    assert client.get("/api/referential").json()["instruments"] == 0
    body = client.post("/api/referential/refresh").json()
    assert body["instruments_created"] == 6
    assert body["status"]["instruments"] == 6
    hits = client.get("/api/instruments/search", params={"q": "oréal"}).json()
    assert hits[0]["name"] == "L'OREAL"
    assert hits[0]["ticker"] == "OR.PA"


def test_api_online_search_and_add(client):
    [result] = client.get("/api/instruments/search/online", params={"q": "nebius"}).json()
    assert result["candidate"]["symbol"] == "NBIS"
    added = client.post("/api/instruments/from-online", json=result["candidate"]).json()
    assert added["ticker"] == "NBIS"
    assert client.get("/api/instruments/search", params={"q": "nbis"}).json()[0]["name"] == (
        "Nebius Group N.V."
    )


def test_api_rejects_invalid_isin(client):
    body = {**NEBIUS.__dict__, "isin": "FR0000000000"}
    assert client.post("/api/instruments/from-online", json=body).status_code == 422


def test_api_reports_euronext_failure(engine):
    def offline():
        raise OSError("hors ligne")

    client = TestClient(create_app(engine=engine, fetch_euronext=offline))
    response = client.post("/api/referential/refresh")
    assert response.status_code == 502
    assert "hors ligne" in response.json()["detail"]


def test_api_without_database_answers_503():
    client = TestClient(create_app())
    assert client.get("/api/instruments/search", params={"q": "x"}).status_code == 503
