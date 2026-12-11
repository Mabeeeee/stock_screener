"""Analyse IA d'une valeur : dossier, synthèse et conversation, en flux.

- Le **dossier** (`research/dossier.py`) est construit à partir de ce que l'application a
  déjà : comptes et valorisation (`research/service.py`, cache), cours et 52 semaines
  (`analysis/service.sheet`), annonces (`research/announcements.read`, cache) et texte des
  publications de résultats (`research/documents.py`, lu une fois puis gardé).
- La **synthèse** est enregistrée (`ai_summary`) avec l'empreinte des données (comptes,
  annonces) : si elles changent, la synthèse est signalée comme dépassée.
- La **conversation** n'est pas enregistrée : le navigateur renvoie l'historique à chaque
  question.

Les réponses sont des flux d'événements (une ligne JSON chacun, voir `api/research.py`) :
`status` (étape en cours), `thinking` (raisonnement du modèle), `text` (réponse), `done`,
`error`. Voir docs/ia.md.
"""

import hashlib
import json
from collections.abc import Iterator
from dataclasses import asdict, dataclass, replace
from datetime import datetime

from sqlmodel import Session

from stock_screener.analysis import service as analysis
from stock_screener.db.models import AiSummary, Instrument
from stock_screener.domain.announcements import Category
from stock_screener.providers.fundamentals import FundamentalsProvider
from stock_screener.providers.llm import LLMError, LLMProvider, Message
from stock_screener.providers.news import HttpGet
from stock_screener.research import announcements as news
from stock_screener.research import documents, prompts
from stock_screener.research import dossier as dz
from stock_screener.research import service as fundamentals_service

MAX_HISTORY = 24  # messages (12 échanges) renvoyés au modèle
MAX_MESSAGE_CHARS = 4_000
SUMMARY_REQUEST = "Fais la synthèse de cette valeur."

Event = dict  # {"type": "status" | "thinking" | "text" | "done" | "error", ...}


class UnknownInstrumentError(LookupError):
    pass


class BadConversationError(ValueError):
    pass


@dataclass(frozen=True)
class SummaryOut:
    content: str
    created_at: datetime
    model: str
    stale: bool  # comptes ou annonces ont changé depuis


@dataclass(frozen=True)
class AiState:
    provider: str
    model: str
    reachable: bool
    model_ready: bool
    detail: str | None  # quoi faire si le modèle n'est pas prêt
    summary: SummaryOut | None


@dataclass(frozen=True)
class Deps:
    """Ce dont le service a besoin (fourni par l'application, simulé en test)."""

    fundamentals: FundamentalsProvider
    llm: LLMProvider
    get: HttpGet  # téléchargement des PDF


# --- Dossier ---------------------------------------------------------------------------


def _accounts(f: fundamentals_service.Fundamentals) -> dz.Accounts | None:
    if f.status != "ok":
        return None
    return dz.Accounts(
        currency=f.currency,
        profile=f.profile.value,
        sector=f.sector,
        industry=f.industry,
        years=[y.label for y in f.years],
        amounts=[dz.Row(r.key, r.values) for r in f.amounts],
        ratios=[dz.Row(r.key, r.values) for r in f.ratios],
        valuation=[dz.Row(r.key, r.values) for r in f.valuation],
        valuation_current=dict(f.valuation_current),
        revenue_cagr=(
            (f.revenue_cagr.value, f.revenue_cagr.first, f.revenue_cagr.last)
            if f.revenue_cagr
            else None
        ),
        not_applicable=list(f.not_applicable),
        source=f.source,
    )


def _base_input(session: Session, deps: Deps, instrument_id: int, now: datetime):
    instrument = session.get(Instrument, instrument_id)
    if instrument is None:
        raise UnknownInstrumentError(f"Valeur {instrument_id} inconnue")
    f = fundamentals_service.fundamentals(session, deps.fundamentals, instrument_id, now)
    sheet = analysis.sheet(session, instrument_id, now)
    market = None
    if sheet.quote:
        market = dz.Market(
            currency=sheet.currency,
            price=sheet.quote.price,
            as_of=sheet.quote.as_of,
            change_pct=sheet.quote.change_pct,
            high_52w=sheet.high_52w,
            low_52w=sheet.low_52w,
        )
    ann = news.read(session, instrument_id, now)
    headlines = [
        dz.Headline(a.category, a.published_at, a.title, a.publisher or a.subtype)
        for a in ann.items
        if a.category is not Category.INSIDER
    ]
    insiders = [
        dz.Insider(a.published_at, a.insider)
        for a in ann.items
        if a.category is Category.INSIDER and a.insider
    ]
    return dz.DossierInput(
        name=instrument.name,
        isin=instrument.isin,
        ticker=sheet.ticker,
        today=now.date(),
        accounts=_accounts(f),
        market=market,
        headlines=headlines,
        insiders=insiders,
        documents=[],
    )


def fingerprint(data: dz.DossierInput) -> str:
    """Empreinte des données qui changent le fond de l'analyse (comptes, annonces), sans le
    cours ni la date : une synthèse n'est pas « dépassée » à chaque variation du cours."""
    payload = {
        "accounts": asdict(data.accounts) if data.accounts else None,
        "headlines": [(h.category, h.published_at.isoformat(), h.title) for h in data.headlines],
        "insiders": [(i.published_at.isoformat(), i.summary.volume) for i in data.insiders],
    }
    raw = json.dumps(payload, sort_keys=True, default=str, ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def _with_documents(
    session: Session, deps: Deps, instrument_id: int, base: dz.DossierInput, now: datetime
) -> Iterator[Event | dz.DossierInput]:
    """Ajoute le texte des publications de résultats ; annonce chaque lecture de PDF."""
    filings = documents.results_filings(session, instrument_id, now)
    docs = []
    for i, filing in enumerate(filings, 1):
        row = documents.cached(session, filing.url, now)
        if row is None:
            yield {
                "type": "status",
                "text": f"Lecture des publications de résultats ({i}/{len(filings)})…",
            }
            row = documents.read(session, deps.get, filing.url, now)
        docs.append(
            dz.Document(
                title=filing.title,
                published_at=filing.published_at,
                subtype=filing.subtype,
                pages=row.pages,
                text=row.text,
                error=row.error,
            )
        )
    yield replace(base, documents=docs)


def dossier(session: Session, deps: Deps, instrument_id: int, now: datetime) -> str:
    """Le dossier tel qu'envoyé au modèle (bouton « Données envoyées au modèle »)."""
    base = _base_input(session, deps, instrument_id, now)
    full = base
    for item in _with_documents(session, deps, instrument_id, base, now):
        if isinstance(item, dz.DossierInput):
            full = item
    return dz.build(full)


# --- État ------------------------------------------------------------------------------


def state(session: Session, deps: Deps, instrument_id: int, now: datetime) -> AiState:
    base = _base_input(session, deps, instrument_id, now)
    status = deps.llm.status()
    row = session.get(AiSummary, instrument_id)
    summary = (
        SummaryOut(row.content, row.created_at, row.model, row.dossier_hash != fingerprint(base))
        if row
        else None
    )
    return AiState(
        provider=deps.llm.name,
        model=deps.llm.model,
        reachable=status.reachable,
        model_ready=status.model_ready,
        detail=status.detail,
        summary=summary,
    )


# --- Flux ------------------------------------------------------------------------------


def _prepare(session, deps, instrument_id, now) -> Iterator[Event | tuple[str, str]]:
    """Événements de préparation, puis ("dossier", texte) et ("fingerprint", empreinte)."""
    yield {"type": "status", "text": "Préparation du dossier (comptes, cours, annonces)…"}
    base = _base_input(session, deps, instrument_id, now)
    full = base
    for item in _with_documents(session, deps, instrument_id, base, now):
        if isinstance(item, dz.DossierInput):
            full = item
        else:
            yield item
    yield ("fingerprint", fingerprint(base))
    yield ("dossier", dz.build(full))


def _generate(deps: Deps, messages: list[Message]) -> Iterator[Event]:
    yield {"type": "status", "text": f"{deps.llm.model} lit le dossier…"}
    for chunk in deps.llm.chat(messages):
        yield {"type": chunk.kind, "text": chunk.text}


def summary_stream(
    session: Session, deps: Deps, instrument_id: int, now: datetime
) -> Iterator[Event]:
    """Synthèse en flux ; enregistrée à la fin si elle est complète."""
    try:
        context: dict[str, str] = {}
        for item in _prepare(session, deps, instrument_id, now):
            if isinstance(item, tuple):
                context[item[0]] = item[1]
            else:
                yield item
        messages = [
            Message("system", prompts.SYSTEM + context["dossier"]),
            Message("user", prompts.SUMMARY),
        ]
        parts = []
        for event in _generate(deps, messages):
            if event["type"] == "text":
                parts.append(event["text"])
            yield event
        content = "".join(parts).strip()
        if not content:
            yield {"type": "error", "message": "Le modèle n'a rien répondu."}
            return
        row = session.get(AiSummary, instrument_id) or AiSummary(
            instrument_id=instrument_id, dossier_hash="", model="", created_at=now, content=""
        )
        row.dossier_hash, row.model, row.created_at, row.content = (
            context["fingerprint"],
            deps.llm.model,
            now,
            content,
        )
        session.add(row)
        session.commit()
        yield {"type": "done", "created_at": now.isoformat(), "model": deps.llm.model}
    except LLMError as exc:
        yield {"type": "error", "message": str(exc)}


def check_conversation(history: list[Message]) -> list[Message]:
    """Historique envoyé par le navigateur : rôles valides, dernière question de l'utilisateur,
    messages raccourcis, au plus `MAX_HISTORY`."""
    if not history or history[-1].role != "user":
        raise BadConversationError("La conversation doit se terminer par une question.")
    if any(m.role not in ("user", "assistant") for m in history):
        raise BadConversationError("Rôle de message inconnu.")
    if not history[-1].content.strip():
        raise BadConversationError("Question vide.")
    kept = history[-MAX_HISTORY:]
    if kept[0].role == "assistant":  # commencer par une question
        kept = kept[1:]
    return [Message(m.role, m.content[:MAX_MESSAGE_CHARS]) for m in kept]


def chat_stream(
    session: Session,
    deps: Deps,
    instrument_id: int,
    now: datetime,
    history: list[Message],
) -> Iterator[Event]:
    """Réponse à la dernière question de `history` (déjà vérifié par `check_conversation`)."""
    try:
        dossier_text = ""
        for item in _prepare(session, deps, instrument_id, now):
            if isinstance(item, tuple):
                if item[0] == "dossier":
                    dossier_text = item[1]
            else:
                yield item
        # La dernière synthèse, si elle existe, sert de début de conversation
        previous = session.get(AiSummary, instrument_id)
        opening = (
            [Message("user", SUMMARY_REQUEST), Message("assistant", previous.content)]
            if previous
            else []
        )
        messages = [Message("system", prompts.SYSTEM + dossier_text), *opening, *history]
        yield from _generate(deps, messages)
        yield {"type": "done"}
    except LLMError as exc:
        yield {"type": "error", "message": str(exc)}
