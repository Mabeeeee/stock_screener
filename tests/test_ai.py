"""Analyse IA : dossier, publications de résultats, service, routes et client Ollama.

Aucun vrai modèle n'est appelé : `FakeLLM` répond en flux, Ollama est simulé avec
`httpx.MockTransport`. Voir docs/ia.md.
"""

import json
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient
from price_fakes import NOW, add_instrument, bar

from stock_screener.api import create_app
from stock_screener.db.models import AiSummary, Announcement, DocumentText, PriceBar
from stock_screener.domain.announcements import Category, InsiderSummary
from stock_screener.domain.bars import session_ts
from stock_screener.domain.enums import BarInterval
from stock_screener.domain.market import Extreme
from stock_screener.providers.fundamentals import FiscalYear, Statements
from stock_screener.providers.llm import Chunk, LLMError, LLMStatus, Message
from stock_screener.providers.ollama import Ollama
from stock_screener.research import ai, documents
from stock_screener.research import dossier as dz
from stock_screener.research.announcements import INFO_FINANCIERE

Y24, Y25 = date(2024, 12, 31), date(2025, 12, 31)


def at(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=UTC)


# --- Dossier (fonction pure) -----------------------------------------------------------


def accounts(**over) -> dz.Accounts:
    base = dict(
        currency="EUR",
        profile="industrial",
        sector="Industrials",
        industry="Engineering & Construction",
        years=["2024", "2025"],
        amounts=[dz.Row("revenue", [72.8e9, 75.7e9]), dz.Row("net_debt", [18.5e9, None])],
        ratios=[dz.Row("revenue_growth", [None, 0.04]), dz.Row("net_debt_to_ebitda", [1.5, 1.3])],
        valuation=[dz.Row("per", [11.5, 13.6]), dz.Row("market_cap", [56.1e9, 66.7e9])],
        valuation_current={"per": 13.4, "market_cap": 65.7e9},
        revenue_cagr=(0.066, "2022", "2025"),
        not_applicable=[],
        source="yfinance",
    )
    return dz.Accounts(**(base | over))


def headline(category: Category, day: str, title: str, detail: str | None = None):
    return dz.Headline(category, at(f"{day}T08:00:00"), title, detail)


def dossier_input(**over) -> dz.DossierInput:
    base = dict(
        name="VINCI",
        isin="FR0000125486",
        ticker="DG.PA",
        today=date(2026, 12, 10),
        accounts=accounts(),
        market=dz.Market(
            "EUR",
            118.25,
            at("2026-12-10T16:25:00"),
            -0.005,
            Extreme(143.15, date(2026, 2, 26)),
            Extreme(104.25, date(2026, 10, 1)),
        ),
        headlines=[
            headline(
                Category.RESULTS, "2026-10-22", "VINCI - 9M 2026", "Informations privilégiées"
            ),
            headline(Category.PRESS, "2026-11-20", "Vinci remporte un contrat", "Les Echos"),
        ],
        insiders=[
            dz.Insider(
                at("2026-10-27T17:00:00"),
                InsiderSummary(
                    "René MEDORI, ADMINISTRATEUR",
                    "buy",
                    ["Acquisition"],
                    70250.0,
                    8.7e6,
                    123.95,
                    "EUR",
                    None,
                    None,
                    None,
                ),
            )
        ],
        documents=[
            dz.Document(
                "VINCI - 9M 2026",
                at("2026-10-22T16:00:00"),
                "Informations privilégiées",
                10,
                "COMMUNIQUÉ DE PRESSE\nCarnet de commandes 75,4 Md€",
                None,
            )
        ],
    )
    return dz.DossierInput(**(base | over))


def test_dossier_sections_and_formats():
    text = dz.build(dossier_input())
    assert text.startswith("# Dossier : VINCI (DG.PA)")
    assert "Date du jour : 10/12/2026" in text and "Profil : industriel" in text
    # Cours à l'heure de Paris, écart au plus haut calculé
    assert "118,25 EUR (au 10/12/2026 17:25)" in text
    assert "écart du cours au plus haut : \u221217,4 %" in text
    assert "| Chiffre d'affaires | 72,8 Md EUR | 75,7 Md EUR |" in text
    assert "| 18,5 Md EUR | n.d. |" in text  # montant manquant
    assert "| Croissance du CA sur un an | n.s. | +4,0 % |" in text
    assert "| PER (capitalisation / résultat net = cours / BPA) | 11,5x | 13,6x | 13,4x |" in text
    assert "Croissance annuelle moyenne du CA : +6,6 % (2022 → 2025)" in text
    assert "Achat · 70 250 titres · 8,7 M EUR (cours moyen 123,95 EUR) — René MEDORI" in text
    assert "- 20/11/2026 : Vinci remporte un contrat (Les Echos)" in text
    assert "### Communiqués de la société\nAucune." in text
    assert "Carnet de commandes 75,4 Md€" in text
    # Pas de position personnelle dans le dossier
    assert "PRU" not in text and "plus-value" not in text


def test_dossier_without_accounts_nor_prices():
    text = dz.build(dossier_input(accounts=None, market=None, insiders=[], documents=[]))
    assert "Pas de cours en cache" in text
    assert "Aucun compte annuel disponible" in text
    assert "Aucune déclaration." in text
    assert "Aucune publication de résultats" in text


def test_dossier_budget_drops_old_press_then_shortens_documents():
    press = [
        headline(Category.PRESS, f"2026-11-{day:02d}", f"Article {day} " + "x" * 200)
        for day in range(30, 0, -1)  # du plus récent au plus ancien
    ]
    data = dossier_input(headlines=press)
    full = dz.build(data)
    text = dz.build(data, max_chars=len(full) - 1000)
    assert len(text) <= len(full) - 1000
    assert "Article 30 " in text and "Article 1 " not in text  # les plus anciens d'abord

    long_doc = dz.Document("Rapport", at("2026-10-22T16:00:00"), None, 10, "y" * 20_000, None)
    data = dossier_input(headlines=[], documents=[long_doc])
    text = dz.build(data, max_chars=8_000)
    assert len(text) <= 8_000 and "[…]" in text


# --- Publications de résultats ---------------------------------------------------------


def test_clean_text():
    assert documents.clean("  a \u00a0 b \n\n\n c  ") == "a b\nc"
    text = documents.clean("ligne\n" * 100, limit=60)
    assert text.endswith("[…]") and len(text) <= 65


def add_announcement(session, instrument_id, title, day, category=Category.RESULTS, url=None):
    row = Announcement(
        instrument_id=instrument_id,
        source=INFO_FINANCIERE,
        external_id=f"{title}-{day}",
        published_at=at(f"{day}T16:00:00"),
        category=category,
        subtype="Informations privilégiées",
        title=title,
        url=url if url is not None else f"https://info/{title}-{day}.pdf",
    )
    session.add(row)
    session.commit()
    return row


def test_results_filings_dedupes_and_limits(session, monkeypatch):
    instrument, _ = add_instrument(session, "VINCI", "DG.PA")
    add_announcement(session, instrument.id, "Rapport semestriel", "2026-06-20")
    add_announcement(session, instrument.id, "Rapport semestriel", "2026-06-21")  # doublon
    add_announcement(session, instrument.id, "Trafic", "2026-11-17", Category.RELEASE)
    add_announcement(session, instrument.id, "Ancien", "2026-01-10")  # hors fenêtre de 6 mois
    for i in range(5):
        add_announcement(session, instrument.id, f"Résultats {i}", f"2026-{i + 7:02d}-01")
    titles = [a.title for a in documents.results_filings(session, instrument.id, NOW)]
    assert titles == ["Résultats 4", "Résultats 3", "Résultats 2", "Résultats 1"]
    assert len(titles) == documents.MAX_DOCUMENTS
    monkeypatch.setattr(documents, "MAX_DOCUMENTS", 20)
    titles = [a.title for a in documents.results_filings(session, instrument.id, NOW)]
    assert titles.count("Rapport semestriel") == 1 and "Trafic" not in titles
    assert "Ancien" not in titles


def test_document_cache_and_retry(session, monkeypatch):
    calls = []

    def get(url, params):
        calls.append(url)
        if "cassé" in url:
            raise httpx.ConnectError("hors ligne")
        return b"%PDF"

    monkeypatch.setattr(documents, "pdf_text", lambda data, max_pages: ("Texte  lu\n\n", 3))
    row = documents.read(session, get, "https://info/ok.pdf", NOW)
    assert row.text == "Texte lu" and row.pages == 3 and row.error is None
    assert documents.cached(session, "https://info/ok.pdf", NOW + timedelta(days=300))

    row = documents.read(session, get, "https://info/cassé.pdf", NOW)
    assert row.text is None and "hors ligne" in row.error
    assert documents.cached(session, "https://info/cassé.pdf", NOW + timedelta(minutes=59))
    assert documents.cached(session, "https://info/cassé.pdf", NOW + documents.RETRY_AFTER) is None
    assert documents.cached(session, "https://info/inconnu.pdf", NOW) is None


# --- Service ---------------------------------------------------------------------------


class FakeFundamentals:
    name = "fake"

    def annual(self, ticker):
        common = dict(ebitda=200.0, net_debt=300.0, equity=1000.0, shares=10.0, revenue=900.0)
        return Statements(
            "EUR",
            "Industrials",
            "Engineering & Construction",
            [
                FiscalYear(Y24, dict(net_income=80.0, free_cash_flow=40.0, **common)),
                FiscalYear(Y25, dict(net_income=100.0, free_cash_flow=60.0, **common)),
            ],
        )


class FakeLLM:
    name = "fake"
    model = "fake-model"

    def __init__(self, answer="### Faits marquants\nRAS.", fail: str | None = None):
        self.answer = answer
        self.fail = fail
        self.calls: list[list[Message]] = []
        self.ready = LLMStatus(True, True, None)

    def status(self):
        return self.ready

    def chat(self, messages):
        self.calls.append(messages)
        if self.fail:
            raise LLMError(self.fail)
        yield Chunk("thinking", "Je réfléchis.")
        for word in self.answer.split(" "):
            yield Chunk("text", word + " ")


@pytest.fixture
def vinci(session):
    instrument, listing = add_instrument(session, "VINCI", "DG.PA")
    instrument.isin = "FR0000125486"
    for day, close in {Y24: 80.0, Y25: 120.0, NOW.date(): 150.0}.items():
        b = bar(session_ts(day), close)
        session.add(
            PriceBar(
                listing_id=listing.id,
                interval=BarInterval.D1,
                ts=b.ts,
                open=b.open,
                high=b.high,
                low=b.low,
                close=b.close,
                volume=b.volume,
            )
        )
    session.commit()
    add_announcement(session, instrument.id, "VINCI - 9M 2026", "2026-10-22")
    return instrument.id


@pytest.fixture
def pdf(monkeypatch):
    monkeypatch.setattr(documents, "pdf_text", lambda data, max_pages: ("Carnet 75,4 Md€", 2))
    return lambda url, params: b"%PDF"


def deps(llm=None, get=None) -> ai.Deps:
    return ai.Deps(FakeFundamentals(), llm or FakeLLM(), get or (lambda url, params: b""))


def test_dossier_from_the_database(session, vinci, pdf):
    text = ai.dossier(session, deps(get=pdf), vinci, NOW)
    assert "# Dossier : VINCI (DG.PA)" in text
    assert "| PER (capitalisation / résultat net = cours / BPA) | 10,0x | 12,0x | 15,0x |" in text
    assert "- 22/10/2026 : VINCI - 9M 2026 (Informations privilégiées)" in text
    assert "Carnet 75,4 Md€" in text  # texte du PDF
    assert session.get(DocumentText, "https://info/VINCI - 9M 2026-2026-10-22.pdf").pages == 2


def test_summary_stream_saves_and_state_reports_stale(session, vinci, pdf):
    llm = FakeLLM()
    events = list(ai.summary_stream(session, deps(llm, pdf), vinci, NOW))
    kinds = [e["type"] for e in events]
    assert kinds[0] == "status" and "thinking" in kinds and kinds[-1] == "done"
    assert any("Lecture des publications" in e.get("text", "") for e in events)
    system, user = llm.calls[0]
    assert system.role == "system" and "# Dossier : VINCI" in system.content
    assert user.content.startswith("Rédige la synthèse")
    saved = session.get(AiSummary, vinci)
    assert saved.content == "### Faits marquants\nRAS." and saved.model == "fake-model"

    state = ai.state(session, deps(llm, pdf), vinci, NOW + timedelta(hours=2))
    assert state.model_ready and state.summary.stale is False  # le cours a pu changer : pas grave
    add_announcement(session, vinci, "Nouveau communiqué", "2026-12-01", Category.RELEASE)
    assert ai.state(session, deps(llm, pdf), vinci, NOW).summary.stale is True


def test_summary_stream_reports_model_errors(session, vinci, pdf):
    events = list(
        ai.summary_stream(session, deps(FakeLLM(fail="Ollama injoignable"), pdf), vinci, NOW)
    )
    assert events[-1] == {"type": "error", "message": "Ollama injoignable"}
    assert session.get(AiSummary, vinci) is None
    events = list(ai.summary_stream(session, deps(FakeLLM(answer=""), pdf), vinci, NOW))
    assert events[-1]["type"] == "error"


def test_chat_starts_from_the_last_summary(session, vinci, pdf):
    llm = FakeLLM(answer="Le PER est de 15x.")
    list(ai.chat_stream(session, deps(llm, pdf), vinci, NOW, [Message("user", "PER ?")]))
    assert [m.role for m in llm.calls[-1]] == ["system", "user"]
    session.add(
        AiSummary(
            instrument_id=vinci, dossier_hash="x", model="m", created_at=NOW, content="Synthèse"
        )
    )
    session.commit()
    history = [
        Message("user", "PER ?"),
        Message("assistant", "15x"),
        Message("user", "Et la dette ?"),
    ]
    events = list(ai.chat_stream(session, deps(llm, pdf), vinci, NOW, history))
    roles = [(m.role, m.content) for m in llm.calls[-1]][1:]
    assert roles[:2] == [("user", ai.SUMMARY_REQUEST), ("assistant", "Synthèse")]
    assert roles[-1] == ("user", "Et la dette ?")
    assert "".join(e["text"] for e in events if e["type"] == "text").strip() == "Le PER est de 15x."


def test_check_conversation():
    with pytest.raises(ai.BadConversationError):
        ai.check_conversation([])
    with pytest.raises(ai.BadConversationError):
        ai.check_conversation([Message("user", "Q"), Message("assistant", "R")])
    with pytest.raises(ai.BadConversationError):
        ai.check_conversation([Message("user", "  ")])
    long = [Message("user" if i % 2 == 0 else "assistant", f"m{i}") for i in range(41)]
    kept = ai.check_conversation(long)
    assert len(kept) <= ai.MAX_HISTORY and kept[0].role == "user" and kept[-1].content == "m40"
    assert len(ai.check_conversation([Message("user", "x" * 9000)])[0].content) == 4000


# --- Routes ----------------------------------------------------------------------------


def lines(response) -> list[dict]:
    return [json.loads(line) for line in response.text.splitlines() if line]


def test_routes(engine, session, vinci, pdf):
    llm = FakeLLM()
    http = TestClient(
        create_app(
            engine=engine,
            fundamentals_provider=FakeFundamentals(),
            llm_provider=llm,
            document_get=pdf,
            clock=lambda: NOW,
        )
    )
    base = f"/api/research/instruments/{vinci}/ai"
    state = http.get(base).json()
    assert state["model"] == "fake-model" and state["model_ready"] and state["summary"] is None
    dossier_text = http.get(f"{base}/dossier")
    assert dossier_text.headers["content-type"].startswith("text/plain")
    assert "# Dossier : VINCI" in dossier_text.text

    response = http.post(f"{base}/summary")
    assert response.headers["content-type"].startswith("application/x-ndjson")
    assert lines(response)[-1]["type"] == "done"
    assert http.get(base).json()["summary"]["content"].startswith("### Faits marquants")

    body = {"messages": [{"role": "user", "content": "PER ?"}]}
    assert lines(http.post(f"{base}/chat", json=body))[-1] == {"type": "done"}
    bad = {"messages": [{"role": "assistant", "content": "?"}]}
    assert http.post(f"{base}/chat", json=bad).status_code == 422
    assert http.post("/api/research/instruments/999/ai/summary").status_code == 404
    assert http.get("/api/research/instruments/999/ai").status_code == 404


# --- Client Ollama ---------------------------------------------------------------------


def ollama(handler) -> Ollama:
    return Ollama(model="qwen3:30b", host="http://ollama", transport=httpx.MockTransport(handler))


def test_ollama_status():
    def tags(models):
        return lambda request: httpx.Response(200, json={"models": [{"name": m} for m in models]})

    assert ollama(tags(["qwen3:30b"])).status().model_ready
    missing = ollama(tags(["llama3:8b"])).status()
    assert (
        missing.reachable and not missing.model_ready and "ollama pull qwen3:30b" in missing.detail
    )

    def down(request):
        raise httpx.ConnectError("refusé")

    off = ollama(down).status()
    assert not off.reachable and "ollama serve" in off.detail


def test_ollama_chat_streams_thinking_and_text():
    sent = {}

    def handler(request):
        if request.url.path == "/api/show":
            return httpx.Response(200, json={"capabilities": ["completion", "thinking"]})
        sent.update(json.loads(request.content))
        body = "\n".join(
            json.dumps(x)
            for x in [
                {"message": {"role": "assistant", "thinking": "Hmm"}, "done": False},
                {"message": {"role": "assistant", "content": "Bon"}, "done": False},
                {"message": {"role": "assistant", "content": "jour"}, "done": False},
                {"message": {"role": "assistant", "content": ""}, "done": True},
            ]
        )
        return httpx.Response(200, content=body.encode())

    chunks = list(ollama(handler).chat([Message("user", "Salut")]))
    assert chunks == [Chunk("thinking", "Hmm"), Chunk("text", "Bon"), Chunk("text", "jour")]
    assert sent["think"] is True and sent["stream"] is True
    assert sent["options"] == {"num_ctx": 32768, "temperature": 0.2}
    assert sent["messages"] == [{"role": "user", "content": "Salut"}]


def test_ollama_chat_errors():
    def no_thinking(request):
        if request.url.path == "/api/show":
            return httpx.Response(200, json={"capabilities": ["completion"]})
        assert json.loads(request.content)["think"] is False
        return httpx.Response(404, json={"error": "model 'qwen3:30b' not found"})

    with pytest.raises(LLMError, match="not found"):
        list(ollama(no_thinking).chat([Message("user", "x")]))

    def mid_stream(request):
        if request.url.path == "/api/show":
            return httpx.Response(200, json={"capabilities": []})
        return httpx.Response(200, content=b'{"error": "out of memory"}\n')

    with pytest.raises(LLMError, match="out of memory"):
        list(ollama(mid_stream).chat([Message("user", "x")]))

    def down(request):
        raise httpx.ConnectError("refusé")

    with pytest.raises(LLMError, match="injoignable"):
        list(ollama(down).chat([Message("user", "x")]))
