"""Annonces : sources (format réel), classement, presse, dirigeants, cache, routes."""

import json
from datetime import UTC, date, datetime, timedelta

import news_samples as samples
import pytest
from fastapi.testclient import TestClient
from price_fakes import NOW, add_instrument

from stock_screener.api import create_app
from stock_screener.db.models import Announcement
from stock_screener.domain import announcements as d
from stock_screener.domain.announcements import Category
from stock_screener.providers.amf_bdif import AmfBdif, parse_declarations, pick_issuer
from stock_screener.providers.info_financiere import InfoFinanciere
from stock_screener.providers.news import (
    Article,
    DeclarationRef,
    Filing,
    Issuer,
    NewsError,
)
from stock_screener.providers.press import GoogleNews, YahooNews, parse_google_rss
from stock_screener.research import announcements as news
from stock_screener.research.announcements import (
    AMF,
    DOCUMENTS_PER_REFRESH,
    GOOGLE_NEWS,
    INFO_FINANCIERE,
    MAX_AGE,
    RETRY_AFTER,
    NewsSources,
)

SINCE = NOW - timedelta(days=183)


def at(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=UTC)


# --- Sources ---------------------------------------------------------------------------


def test_info_financiere_parses_records_and_sends_the_isin():
    calls = []

    def get(url, params):
        calls.append(params)
        return samples.infofi_body()

    filings = InfoFinanciere(get).filings("FR0013227113", SINCE)
    assert len(filings) == 6
    first = filings[0]
    assert first.published_at == at("2026-12-04T16:45:00")
    assert first.language == "fr" and first.url.endswith("FR1.pdf")
    assert 'iso_cd_isi="FR0013227113"' in calls[0]["where"]
    assert "date'2026-06-04'" in calls[0]["where"]


def test_info_financiere_failure():
    def boom(url, params):
        raise ConnectionError("hors ligne")

    with pytest.raises(NewsError, match="hors ligne"):
        InfoFinanciere(boom).filings("FR0013227113", SINCE)


def test_google_rss_strips_the_publisher_and_old_items():
    articles = parse_google_rss(samples.GOOGLE_RSS)
    assert articles[0].title == "Soitec : la photonique prend le relais"
    assert articles[0].publisher == "Le Revenu"
    assert articles[0].published_at == at("2026-11-26T08:00:00")
    google = GoogleNews(lambda url, params: samples.GOOGLE_RSS)
    recent = google.articles("Soitec", None, SINCE)
    assert "Vieil article Soitec" not in {a.title for a in recent}


def test_google_query_and_bad_xml():
    calls = []

    def get(url, params):
        calls.append(params)
        return samples.GOOGLE_RSS

    GoogleNews(get).articles("Air Liquide", None, SINCE)
    assert calls[0]["q"].startswith('"Air Liquide" when:') and calls[0]["hl"] == "fr"
    with pytest.raises(NewsError):
        parse_google_rss(b"<pas du xml")


def test_yahoo_news():
    yahoo = YahooNews(lambda ticker: samples.YAHOO_NEWS)
    articles = yahoo.articles("Soitec", "SOI.PA", SINCE)
    assert [a.publisher for a in articles] == ["Simply Wall St.", "Reuters"]
    assert articles[1].url == "https://www.reuters.com/y2"
    assert yahoo.articles("Soitec", None, SINCE) == []


def test_amf_issuer_and_declarations():
    issuer = pick_issuer(samples.BDIF["result"], "SOITEC")
    assert issuer == Issuer("RS00003402", "SOITEC")
    assert pick_issuer(samples.BDIF["result"], "ORANGE") is None
    refs = parse_declarations(samples.BDIF["result"], SINCE)
    assert [r.external_id for r in refs] == ["2026DD1153051", "2026DD1146333"]
    assert refs[0].published_at == at("2026-11-30T17:06:07.528907")
    assert refs[0].url.endswith("/documents/2026/2026DD1153051/AAA.pdf")

    calls = []

    def get(url, params):
        calls.append(params)
        return json.dumps(samples.BDIF).encode()

    amf = AmfBdif(get)
    assert amf.find_issuer("Soitec").id == "RS00003402"
    amf.declarations("RS00003402", SINCE)
    assert calls[1] == {"jetons": "RS00003402", "typesInformation": "DD", "size": "100"}


# --- Classement ------------------------------------------------------------------------


def filing(when, subtype, title, language, ext):
    return Filing(ext, at(when), "", subtype, title, language, f"https://x/{ext}.pdf")


def test_classify_filing():
    c = d.classify_filing
    assert (
        c("Informations privilégiées", "Soitec publie ses résultats semestriels")
        == Category.RESULTS
    )
    assert (
        c("Informations privilégiées", "Soitec Reports Second Quarter Revenue") == Category.RESULTS
    )
    assert c("Rapports financiers et d'audit annuels", "Document") == Category.RESULTS
    # Période abrégée suivie de l'année
    p = "Informations privilégiées"
    assert c(p, "VINCI : Excellente performance économique au S1 2026") == Category.RESULTS
    assert c(p, "VINCI - 9M 2026 - nouvelles hausses") == Category.RESULTS
    assert c(p, "Q3 2026 update") == Category.RESULTS
    assert c(p, "Accord S1000 signé") == Category.RELEASE
    assert c("Informations privilégiées", "Soitec lance une émission d'obligations") == (
        Category.RELEASE
    )
    assert c("Décision de franchissement de seuil", "Franchissement de seuil") == Category.SECURITY
    assert c("Total du nombre de droits de vote et du capital", "Info") == Category.SECURITY
    assert c("Informations privilégiées", "Orange annonce l'acquisition d'actions propres") == (
        Category.SECURITY
    )
    # Assemblée générale : pas un communiqué de résultats, même si le mot y figure
    assert c("Autres communiqués", "Résultats des votes de l'assemblée générale") == (
        Category.RELEASE
    )


def test_merge_languages_keeps_french_with_english_link():
    filings = [
        filing("2026-11-18T16:45:00", "Informations privilégiées", "Résultats S1", "fr", "F"),
        filing("2026-11-18T16:45:30", "Informations privilégiées", "H1 results", "en", "E"),
        filing("2026-11-18T16:45:00", "Rapports financiers et d'audit annuels", "RFA", "fr", "R"),
        filing("2026-10-01T08:00:00", "Informations privilégiées", "Only English", "en", "O"),
    ]
    merged = d.merge_languages(filings)
    assert [m.filing.external_id for m in merged] == ["F", "R", "O"]
    assert merged[0].alt_url == "https://x/E.pdf" and merged[0].category == Category.RESULTS
    assert merged[1].alt_url is None and merged[2].filing.language == "en"


def article(title, publisher, day, ext=None):
    return Article(ext or title, at(f"2026-12-{day:02d}T08:00:00"), title, publisher, None)


def test_filter_press_keeps_investor_media_naming_the_company():
    articles = [
        article("Soitec : la photonique prend le relais", "Le Revenu", 1),
        article("L'action Soitec dévisse", "Idéal Investisseur", 2),  # pas dans la liste
        article("SOITEC Cours Action SOI, Cotation Bourse", "Boursorama", 3),  # page de cours
        article("Les semi-conducteurs rebondissent", "Les Echos", 4),  # nom absent
        article("Soitec s'envole", "Les Echos", 5),
        article("Soitec s'envole", "Investir Les Echos", 6),  # doublon : le plus ancien gardé
        article("Soitec shares jump", "Reuters", 7),
    ]
    kept = d.filter_press(articles, "SOITEC")
    assert [(a.title, a.publisher) for a in kept] == [
        ("Soitec shares jump", "Reuters"),
        ("Soitec s'envole", "Les Echos"),
        ("Soitec : la photonique prend le relais", "Le Revenu"),
    ]


def test_mentions_and_media():
    assert d.mentions("L'Oréal relève ses objectifs", "L'OREAL")
    assert d.mentions("Air Liquide : contrat", "AIR LIQUIDE")
    assert not d.mentions("Orangeraie de Versailles", "ORANGE")
    assert d.is_investor_media("Investir Les Echos") and d.is_investor_media("BFM Bourse")
    assert not d.is_investor_media("Idéal Investisseur") and not d.is_investor_media(None)


def test_press_name():
    assert d.press_name("VEOLIA ENVIRON.") == "VEOLIA"
    assert d.press_name("Nebius Group N.V.") == "Nebius"
    assert d.press_name("BNP PARIBAS ACT.A") == "BNP PARIBAS"
    assert d.press_name("ESSILORLUXOTTICA") == "ESSILORLUXOTTICA"
    assert d.press_name("L'OREAL") == "L'OREAL"


# --- Déclarations des dirigeants -------------------------------------------------------


def test_parse_declaration_purchases():
    decl = d.parse_declaration(samples.DD_PURCHASES)
    assert decl.person == "Fonds Stratégique de Participations SAS, ADMINISTRATEUR"
    assert len(decl.trades) == 2
    t = decl.trades[0]
    assert t.trade_date == date(2026, 11, 24) and t.price == 94.4926 and t.volume == 132815
    assert t.currency == "EUR" and t.instrument == "Action" and t.plan is False
    assert t.kind is d.TradeKind.BUY
    s = d.summarize(decl.person, decl.trades)
    assert s.kind == "buy" and s.volume == 233674
    assert s.amount == pytest.approx(132815 * 94.4926 + 100859 * 87.4856)
    assert s.average_price == pytest.approx(s.amount / 233674)
    assert (s.first_date, s.last_date) == (date(2026, 11, 24), date(2026, 11, 25))


def test_performance_shares_are_not_purchases():
    decl = d.parse_declaration(samples.DD_PERFORMANCE_SHARES)
    t = decl.trades[0]
    assert t.plan is True and t.price == 0 and t.kind is d.TradeKind.OTHER
    s = d.summarize(decl.person, decl.trades)
    assert (
        s.kind == "other"
        and s.amount is None
        and len(s.natures) == 1
        and s.natures[0].endswith("actions de performance")
    )


def test_sale_with_french_numbers_and_mixed():
    sale = d.parse_declaration(samples.DD_SALE)
    assert sale.person == "Jean Exemple, Directeur général"
    assert sale.trades[0].price == 1250.5 and sale.trades[0].volume == 1000
    assert sale.trades[0].kind is d.TradeKind.SELL
    buy = d.parse_declaration(samples.DD_PURCHASES).trades[0]
    assert d.summarize(None, [buy, sale.trades[0]]).kind == "mixed"
    assert d.parse_declaration("rien d'exploitable").trades == []


# --- Cache et service ------------------------------------------------------------------


class FakeFilings:
    name = "fake"

    def __init__(self):
        self.calls = 0
        self.error = None
        self.items = [
            filing("2026-11-18T16:45:00", "Informations privilégiées", "Résultats S1", "fr", "F"),
            filing("2026-11-18T16:45:00", "Informations privilégiées", "H1 results", "en", "E"),
            filing(
                "2026-10-16T13:47:00", "Décision de franchissement de seuil", "Seuil", "fr", "S"
            ),
        ]

    def filings(self, isin, since):
        self.calls += 1
        if self.error:
            raise NewsError(self.error)
        return self.items


class FakePress:
    name = "fake press"

    def __init__(self, items=None):
        self.queries = []
        self.items = (
            items
            if items is not None
            else [
                article("Soitec s'envole", "Les Echos", 1),
                article("Soitec : à éviter", "Idéal Investisseur", 2),
            ]
        )

    def articles(self, query, ticker, since):
        self.queries.append((query, ticker))
        return self.items


class FakeInsider:
    name = "fake amf"

    def __init__(self):
        self.issuer_calls = 0
        self.documents = 0
        self.refs = [
            DeclarationRef("DD1", at("2026-11-30T17:00:00"), "https://amf/DD1.pdf"),
            DeclarationRef("DD2", at("2026-10-26T17:00:00"), "https://amf/DD2.pdf"),
        ]
        self.broken: set[str] = set()

    def find_issuer(self, name):
        self.issuer_calls += 1
        return Issuer("RS1", "SOITEC") if name.upper() == "SOITEC" else None

    def declarations(self, issuer_id, since):
        return self.refs

    def document_text(self, url):
        self.documents += 1
        if url in self.broken:
            raise NewsError("PDF illisible")
        return samples.DD_PURCHASES if "DD1" in url else samples.DD_PERFORMANCE_SHARES


@pytest.fixture
def sources():
    return NewsSources(FakeFilings(), FakePress(), FakePress([]), FakeInsider())


@pytest.fixture
def soitec(session):
    instrument, _ = add_instrument(session, "SOITEC", "SOI.PA")
    instrument.isin = "FR0013227113"
    session.commit()
    return instrument.id


def test_first_open_reads_every_source(session, sources, soitec):
    out = news.announcements(session, sources, soitec, NOW)
    assert out.counts == {
        "ALL": 5,
        "RESULTS": 1,
        "RELEASE": 0,
        "PRESS": 1,
        "SECURITY": 1,
        "INSIDER": 2,
    }
    results = next(i for i in out.items if i.category == Category.RESULTS)
    assert results.title == "Résultats S1" and results.alt_url == "https://x/E.pdf"
    press = next(i for i in out.items if i.category == Category.PRESS)
    assert press.publisher == "Les Echos"
    insiders = [i for i in out.items if i.category == Category.INSIDER]
    assert insiders[0].insider.kind == "buy" and insiders[1].insider.kind == "other"
    assert out.amf_issuer == "SOITEC" and out.press_name == "SOITEC"
    assert sources.google.queries == [("SOITEC", "SOI.PA")]
    assert all(s.fetched_at == NOW and s.error is None for s in out.sources)


def test_cache_for_an_hour_then_refresh(session, sources, soitec):
    news.announcements(session, sources, soitec, NOW)
    news.announcements(session, sources, soitec, NOW + MAX_AGE - timedelta(seconds=1))
    assert sources.filings.calls == 1
    news.announcements(session, sources, soitec, NOW + MAX_AGE)
    assert sources.filings.calls == 2
    # Les déclarations déjà lues ne sont pas relues
    assert sources.insider.documents == 2 and sources.insider.issuer_calls == 1
    news.announcements(session, sources, soitec, NOW + MAX_AGE, force=True)
    assert sources.filings.calls == 3


def test_failure_keeps_the_cache(session, sources, soitec):
    news.announcements(session, sources, soitec, NOW)
    sources.filings.error = "info-financiere.gouv.fr injoignable"
    later = NOW + MAX_AGE
    out = news.announcements(session, sources, soitec, later)
    status = next(s for s in out.sources if s.key == INFO_FINANCIERE)
    assert status.error == "info-financiere.gouv.fr injoignable" and status.fetched_at == NOW
    assert out.counts["RESULTS"] == 1  # cache gardé
    news.announcements(session, sources, soitec, later + RETRY_AFTER - timedelta(seconds=1))
    assert sources.filings.calls == 2  # pas de nouvelle tentative avant 15 min
    sources.filings.error = None
    out = news.announcements(session, sources, soitec, later + RETRY_AFTER)
    assert next(s for s in out.sources if s.key == INFO_FINANCIERE).error is None


def test_unreadable_declaration_stays_pending(session, sources, soitec):
    sources.insider.broken = {"https://amf/DD2.pdf"}
    out = news.announcements(session, sources, soitec, NOW)
    pending = [i for i in out.items if i.pending]
    assert len(pending) == 1 and pending[0].insider is None
    assert pending[0].title == news.INSIDER_TITLE
    sources.insider.broken = set()
    out = news.announcements(session, sources, soitec, NOW + MAX_AGE)
    assert not any(i.pending for i in out.items)


def test_documents_are_read_in_batches(session, sources, soitec):
    sources.insider.refs = [
        DeclarationRef(f"DD{n}", NOW - timedelta(days=n + 1), f"https://amf/DD{n}.pdf")
        for n in range(DOCUMENTS_PER_REFRESH + 3)
    ]
    out = news.announcements(session, sources, soitec, NOW)
    assert sum(i.pending for i in out.items) == 3
    assert sources.insider.documents == DOCUMENTS_PER_REFRESH


def test_issuer_not_found_is_retried_later(session, sources):
    other, _ = add_instrument(session, "AUTRE", "AUT.PA")
    session.commit()
    out = news.announcements(session, sources, other.id, NOW)
    amf = next(s for s in out.sources if s.key == AMF)
    assert amf.note and out.amf_issuer is None
    news.announcements(session, sources, other.id, NOW + timedelta(days=1), force=True)
    assert sources.insider.issuer_calls == 1  # pas avant 30 jours
    news.announcements(session, sources, other.id, NOW + timedelta(days=31), force=True)
    assert sources.insider.issuer_calls == 2


def test_no_isin_no_ticker(session, sources):
    orphan, _ = add_instrument(session, "SANS TICKER", None)
    session.commit()
    out = news.announcements(session, sources, orphan.id, NOW)
    status = {s.key: s for s in out.sources}
    assert not status[INFO_FINANCIERE].active and not status["YAHOO"].active
    assert sources.filings.calls == 0
    with pytest.raises(news.UnknownInstrumentError):
        news.announcements(session, sources, 999, NOW)


def test_press_name_change_refetches_press(session, sources, soitec):
    news.announcements(session, sources, soitec, NOW)
    out = news.set_press_name(session, sources, soitec, "  Soitec   SA ", NOW)
    assert out.press_name == "Soitec SA" and out.press_name_default == "SOITEC"
    assert sources.google.queries[-1] == ("Soitec SA", "SOI.PA")
    assert sources.filings.calls == 1  # les autres sources ne sont pas relues
    # Retour au nom par défaut
    assert news.set_press_name(session, sources, soitec, "", NOW).press_name == "SOITEC"


def test_old_items_are_hidden_then_purged(session, sources, soitec):
    news.announcements(session, sources, soitec, NOW)
    later = NOW + timedelta(days=500)
    out = news.read(session, soitec, later)
    assert out.items == []
    news.refresh(session, sources, soitec, later, only=set())
    assert session.exec(Announcement.__table__.select()).all() == []


# --- Routes ----------------------------------------------------------------------------


def test_routes(engine, session, sources, soitec):
    http = TestClient(create_app(engine=engine, news_sources=sources, clock=lambda: NOW))
    body = http.get(f"/api/research/instruments/{soitec}/announcements").json()
    assert body["counts"]["ALL"] == 5 and body["window_days"] == 183
    buy = next(i for i in body["items"] if i["insider"] and i["insider"]["kind"] == "buy")
    assert buy["insider"]["first_date"] == "2026-11-24"
    assert {s["key"] for s in body["sources"]} == {INFO_FINANCIERE, GOOGLE_NEWS, "YAHOO", AMF}
    http.post(f"/api/research/instruments/{soitec}/announcements/refresh")
    assert sources.filings.calls == 2
    r = http.put(f"/api/research/instruments/{soitec}/press-name", json={"name": "Soitec"})
    assert r.status_code == 200 and r.json()["press_name"] == "Soitec"
    assert (
        http.put(
            f"/api/research/instruments/{soitec}/press-name", json={"name": "x" * 81}
        ).status_code
        == 422
    )
    assert http.get("/api/research/instruments/999/announcements").status_code == 404


# --- Vrais services (make test-network) ------------------------------------------------


@pytest.mark.network
def test_real_sources_still_answer():
    now = datetime.now(UTC)
    since = now - timedelta(days=183)
    filings = InfoFinanciere().filings("FR0000120271", since)  # TotalEnergies
    assert filings and all(f.url for f in filings)
    assert GoogleNews().articles("TotalEnergies", None, since)
    amf = AmfBdif()
    issuer = amf.find_issuer("TotalEnergies")
    assert issuer is not None
    refs = amf.declarations(issuer.id, now - timedelta(days=365))
    assert refs and "DETAIL DE LA TRANSACTION" in amf.document_text(refs[0].url)
