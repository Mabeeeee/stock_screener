"""Import des avis Fortuneo en deux temps : aperçu (rien n'est écrit), puis validation.

Aperçu : chaque PDF est lu **en mémoire** (jamais enregistré), chaque opération et chaque
TTF devient une ligne avec un statut :
- NEW            prête à importer ;
- DUPLICATE      déjà importée (même Référence ; même compte + valeur + jour pour la TTF),
                 ou en double dans les fichiers déposés : ignorée ;
- UNKNOWN_VALUE  ISIN introuvable (référentiel, puis Yahoo) : choisir la valeur ;
- CHECK          contrôle de cohérence en échec : bloquée, sauf « importer quand même » ;
- INVALID        champs illisibles : jamais importée.

Validation : les comptes inconnus sont créés (type lu sur l'avis), les valeurs proposées par
Yahoo ajoutées au référentiel, puis toutes les lignes retenues écrites ensemble.
"""

import threading
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal
from enum import StrEnum

from sqlmodel import Session, col, select

from stock_screener.db.models import Instrument, Listing, Trade, Ttf
from stock_screener.domain.currency import major_currency
from stock_screener.domain.enums import AccountKind, Source, TradeKind
from stock_screener.domain.positions import paris_date
from stock_screener.importers import fortuneo
from stock_screener.importers.fortuneo import AvisKind, ParsedOperation, ParsedTtf
from stock_screener.referential import service as referential
from stock_screener.referential.markets import yahoo_exchange
from stock_screener.referential.online import OnlineCandidate, OnlineSearch
from stock_screener.transactions import service as journal
from stock_screener.transactions.service import TransactionError

TTF_LINE = "TTF"


class LineStatus(StrEnum):
    NEW = "NEW"
    DUPLICATE = "DUPLICATE"
    UNKNOWN_VALUE = "UNKNOWN_VALUE"
    CHECK = "CHECK"
    INVALID = "INVALID"


@dataclass
class ValueChoice:
    """Valeur retenue pour un ISIN : déjà au référentiel, ou proposée par Yahoo."""

    name: str
    ticker: str | None
    market: str | None
    instrument_id: int | None = None
    candidate: OnlineCandidate | None = None  # à ajouter au référentiel à la validation


@dataclass
class ImportLine:
    id: str
    file: str
    kind: str  # BUY, SELL ou TTF
    account_number: str | None
    account_kind: AccountKind | None
    isin: str
    name: str  # libellé de l'avis
    trade_date: date
    executed_at: datetime | None = None
    reference: str | None = None
    venue: str | None = None
    quantity: Decimal | None = None
    price: Decimal | None = None
    currency: str | None = None
    fx_rate: Decimal | None = None
    gross_eur: Decimal | None = None
    fees_eur: Decimal | None = None
    net_eur: Decimal | None = None
    ttf_base_eur: Decimal | None = None
    ttf_rate: Decimal | None = None
    ttf_amount_eur: Decimal | None = None
    status: LineStatus = LineStatus.NEW
    problems: list[str] = field(default_factory=list)  # pourquoi la ligne est bloquée
    warnings: list[str] = field(default_factory=list)  # pour information
    value: ValueChoice | None = None
    candidates: list[ValueChoice] = field(default_factory=list)


@dataclass
class FileReport:
    name: str
    kind: AvisKind
    lines: int
    problems: list[str]


@dataclass
class NewAccount:
    number: str
    kind: AccountKind


@dataclass
class Preview:
    id: str
    files: list[FileReport]
    lines: list[ImportLine]
    new_accounts: list[NewAccount]


# --- Aperçu ----------------------------------------------------------------------------


def preview(
    session: Session, files: list[tuple[str, bytes]], online: OnlineSearch | None
) -> Preview:
    reports, lines = [], []
    for name, data in files:
        avis = fortuneo.parse_pdf(data)
        file_lines = [_op_line(name, avis, op) for op in avis.operations]
        file_lines += [_ttf_line(name, avis, t) for t in avis.ttfs]
        if avis.account_number is None:
            for line in file_lines:
                line.problems.append("Numéro de compte introuvable sur l'avis")
        reports.append(FileReport(name, avis.kind, len(file_lines), avis.problems))
        lines += file_lines

    resolver = _Resolver(session, online)
    for line in lines:
        resolver.resolve(line)
    _flag_duplicates(session, lines)
    _flag_ttf_without_buy(session, lines)
    for line in lines:
        line.status = _status(line)
    lines.sort(key=_chronological)

    known = {a.number for a in journal.list_accounts(session)}
    new_accounts = {}
    for line in lines:
        if line.account_number and line.account_number not in known:
            new_accounts.setdefault(
                line.account_number,
                NewAccount(line.account_number, line.account_kind or AccountKind.CTO),
            )
    return Preview(uuid.uuid4().hex, reports, lines, list(new_accounts.values()))


def _chronological(line: ImportLine) -> tuple[date, str]:
    moment = line.executed_at.astimezone(UTC).isoformat() if line.executed_at else ""
    return line.trade_date, moment


def _op_line(file: str, avis: fortuneo.ParsedAvis, op: ParsedOperation) -> ImportLine:
    return ImportLine(
        id=f"op:{op.reference}",
        file=file,
        kind=op.kind.value if op.kind else "?",
        account_number=avis.account_number,
        account_kind=avis.account_kind,
        isin=op.isin,
        name=op.name,
        trade_date=op.trade_date,
        executed_at=op.executed_at,
        reference=op.reference,
        venue=op.venue,
        quantity=op.quantity,
        price=op.price,
        currency=op.currency,
        fx_rate=op.fx_rate,
        gross_eur=op.gross_eur,
        fees_eur=op.fees_eur,
        net_eur=op.net_eur,
        problems=list(op.problems),
    )


def _ttf_line(file: str, avis: fortuneo.ParsedAvis, t: ParsedTtf) -> ImportLine:
    return ImportLine(
        id=f"ttf:{avis.account_number}:{t.isin}:{t.trade_date.isoformat()}",
        file=file,
        kind=TTF_LINE,
        account_number=avis.account_number,
        account_kind=avis.account_kind,
        isin=t.isin,
        name=t.name,
        trade_date=t.trade_date,
        quantity=t.quantity,
        ttf_base_eur=t.base_eur,
        ttf_rate=t.rate,
        ttf_amount_eur=t.amount_eur,
        problems=list(t.problems),
    )


def _is_invalid(line: ImportLine) -> bool:
    if line.account_number is None:
        return True
    if line.kind == TTF_LINE:
        return None in (line.quantity, line.ttf_base_eur, line.ttf_rate, line.ttf_amount_eur)
    return line.kind == "?" or None in (
        line.executed_at,
        line.quantity,
        line.price,
        line.gross_eur,
        line.net_eur,
    )


def _status(line: ImportLine) -> LineStatus:
    if _is_invalid(line):
        return LineStatus.INVALID
    if line.status is LineStatus.DUPLICATE:
        return LineStatus.DUPLICATE
    if line.value is None:
        return LineStatus.UNKNOWN_VALUE
    if line.problems:
        return LineStatus.CHECK
    return LineStatus.NEW


class _Resolver:
    """ISIN → valeur : référentiel local, puis recherche Yahoo par ISIN (une fois par ISIN)."""

    def __init__(self, session: Session, online: OnlineSearch | None):
        self.session = session
        self.online = online
        self.cache: dict[str, tuple[ValueChoice | None, list[ValueChoice], str | None]] = {}

    def resolve(self, line: ImportLine) -> None:
        if line.isin not in self.cache:
            self.cache[line.isin] = self._lookup(line.isin, fortuneo.venue_mic(line.venue))
        value, candidates, warning = self.cache[line.isin]
        line.value, line.candidates = value, candidates
        if warning:
            line.warnings.append(warning)

    def _lookup(self, isin: str, mic: str | None):
        instrument = self.session.exec(select(Instrument).where(Instrument.isin == isin)).first()
        if instrument is not None:
            listing = _pricing(self.session, instrument.id)
            if listing is not None:
                return (
                    ValueChoice(instrument.name, listing.ticker, listing.market, instrument.id),
                    [],
                    None,
                )
        if self.online is None:
            return None, [], None
        try:
            hits = referential.search_online(self.session, isin, self.online)
        except Exception as exc:
            return None, [], f"Recherche en ligne indisponible ({exc}) : choisir la valeur"
        candidates = [
            ValueChoice(
                h.candidate.name,
                h.candidate.symbol,
                h.candidate.exchange_label,
                h.instrument_id,
                None if h.instrument_id else h.candidate,
            )
            for h in hits
        ]
        if not candidates:
            return None, [], None
        # Préférer la place d'exécution de l'avis, sinon le premier résultat de Yahoo
        best = next(
            (c for c, h in zip(candidates, hits, strict=True)
             if mic and yahoo_exchange(h.candidate.exchange).mic == mic),
            candidates[0],
        )  # fmt: skip
        warning = None
        if best.instrument_id is None:
            warning = f"Valeur ajoutée au référentiel à l'import : {best.name} ({best.ticker})"
        return best, candidates, warning


def _pricing(session: Session, instrument_id: int) -> Listing | None:
    return session.exec(
        select(Listing).where(
            Listing.instrument_id == instrument_id, col(Listing.is_pricing).is_(True)
        )
    ).first()


def _flag_duplicates(session: Session, lines: list[ImportLine]) -> None:
    accounts = {a.number: a.id for a in journal.list_accounts(session)}
    seen: set[str] = set()
    for line in lines:
        if line.id in seen:
            line.status = LineStatus.DUPLICATE
            line.warnings.append("En double dans les fichiers déposés")
            continue
        seen.add(line.id)
        account_id = accounts.get(line.account_number or "")
        if account_id is None:
            continue
        if line.kind == TTF_LINE:
            instrument_id = line.value.instrument_id if line.value else None
            exists = instrument_id is not None and _ttf_exists(
                session, account_id, instrument_id, line.trade_date
            )
        else:
            exists = _trade_exists(session, account_id, line.reference)
        if exists:
            line.status = LineStatus.DUPLICATE
            line.warnings.append("Déjà importée")


def _trade_exists(session: Session, account_id: int, reference: str | None) -> bool:
    return (
        session.exec(
            select(Trade.id).where(
                Trade.account_id == account_id,
                Trade.source == Source.FORTUNEO_PDF,
                Trade.source_ref == reference,
            )
        ).first()
        is not None
    )


def _ttf_exists(session: Session, account_id: int, instrument_id: int, day: date) -> bool:
    return (
        session.exec(
            select(Ttf.id).where(
                Ttf.account_id == account_id,
                Ttf.instrument_id == instrument_id,
                Ttf.trade_date == day,
            )
        ).first()
        is not None
    )


def _flag_ttf_without_buy(session: Session, lines: list[ImportLine]) -> None:
    """Information seulement : l'avis d'opérations n'est peut-être pas encore importé."""
    buys = {(x.isin, x.trade_date) for x in lines if x.kind == TradeKind.BUY.value}
    for line in lines:
        if line.kind != TTF_LINE or (line.isin, line.trade_date) in buys:
            continue
        instrument_id = line.value.instrument_id if line.value else None
        if instrument_id is not None and _bought_on(session, instrument_id, line.trade_date):
            continue
        line.warnings.append(
            "Aucun achat de cette valeur ce jour-là (avis d'opérations pas encore importé ?) : "
            "la TTF comptera dans le PRU une fois l'achat importé"
        )


def _bought_on(session: Session, instrument_id: int, day: date) -> bool:
    trades = session.exec(
        select(Trade).where(Trade.instrument_id == instrument_id, Trade.kind == TradeKind.BUY)
    ).all()
    return any(paris_date(t.executed_at) == day for t in trades)


# --- Mémoire des aperçus ---------------------------------------------------------------


class PreviewStore:
    """Aperçus en attente de validation, en mémoire (les plus anciens sont oubliés)."""

    def __init__(self, capacity: int = 10):
        self.capacity = capacity
        self._items: OrderedDict[str, Preview] = OrderedDict()
        self._lock = threading.Lock()

    def put(self, item: Preview) -> None:
        with self._lock:
            self._items[item.id] = item
            while len(self._items) > self.capacity:
                self._items.popitem(last=False)

    def pop(self, preview_id: str) -> Preview | None:
        with self._lock:
            return self._items.pop(preview_id, None)

    def get(self, preview_id: str) -> Preview | None:
        with self._lock:
            return self._items.get(preview_id)


# --- Validation ------------------------------------------------------------------------


@dataclass
class Decision:
    include: bool = True  # False : ligne écartée
    force: bool = False  # importer une ligne « à vérifier »
    instrument_id: int | None = None  # valeur choisie (valeur inconnue, ou correction)


class LineOutcome(StrEnum):
    IMPORTED = "IMPORTED"
    SKIPPED = "SKIPPED"
    ERROR = "ERROR"


@dataclass
class LineResult:
    id: str
    outcome: LineOutcome
    messages: list[str] = field(default_factory=list)


@dataclass
class CommitResult:
    trades: int
    ttfs: int
    accounts_created: list[str]
    instruments_added: list[str]
    lines: list[LineResult]


def _skip_reason(line: ImportLine, decision: Decision) -> str | None:
    if not decision.include:
        return "Écartée"
    if line.status is LineStatus.INVALID:
        return "Illisible : " + "; ".join(line.problems or ["champs manquants"])
    if line.status is LineStatus.DUPLICATE:
        return "Déjà importée"
    if line.status is LineStatus.CHECK and not decision.force:
        return "À vérifier : " + "; ".join(line.problems)
    if line.value is None and decision.instrument_id is None:
        return "Valeur inconnue : à choisir"
    return None


def commit(
    session: Session,
    item: Preview,
    decisions: dict[str, Decision],
    online: OnlineSearch | None,
) -> CommitResult:
    results: dict[str, LineResult] = {}
    retained: list[ImportLine] = []
    for line in item.lines:
        reason = _skip_reason(line, decisions.get(line.id, Decision()))
        if reason:
            results[line.id] = LineResult(line.id, LineOutcome.SKIPPED, [reason])
        else:
            retained.append(line)

    # 1. Comptes inconnus (type lu sur l'avis)
    accounts = {a.number: a.id for a in journal.list_accounts(session)}
    created = []
    for line in retained:
        if line.account_number not in accounts:
            kind = line.account_kind or AccountKind.CTO
            account = journal.create_account(session, line.account_number, kind)
            accounts[account.number] = account.id
            created.append(account.number)

    # 2. Valeurs : choix de l'aperçu, ajout depuis Yahoo, ISIN retenu
    instruments: dict[str, int] = {}
    added = []
    for line in list(retained):
        decision = decisions.get(line.id, Decision())
        try:
            key = f"{line.isin}:{decision.instrument_id}"
            if key not in instruments:
                instruments[key] = _instrument_for(session, line, decision, online, added)
        except (TransactionError, ValueError) as exc:
            results[line.id] = LineResult(line.id, LineOutcome.ERROR, [str(exc)])
            retained.remove(line)

    # 3. Écriture : opérations dans l'ordre chronologique (ventes contrôlées), puis TTF
    trades = ttfs = 0
    retained.sort(key=lambda x: (x.kind == TTF_LINE, *_chronological(x)))
    for line in retained:
        decision = decisions.get(line.id, Decision())
        instrument_id = instruments[f"{line.isin}:{decision.instrument_id}"]
        account_id = accounts[line.account_number]
        messages = list(line.warnings)
        try:
            if line.kind == TTF_LINE:
                if _ttf_exists(session, account_id, instrument_id, line.trade_date):
                    raise TransactionError("Déjà importée")
                session.add(_ttf(line, account_id, instrument_id))
                session.flush()
                ttfs += 1
            else:
                if _trade_exists(session, account_id, line.reference):
                    raise TransactionError("Déjà importée")
                written = _write_trade(session, line, account_id, instrument_id)
                messages += written.warnings
                trades += 1
        except TransactionError as exc:
            results[line.id] = LineResult(line.id, LineOutcome.SKIPPED, [str(exc)])
            continue
        results[line.id] = LineResult(line.id, LineOutcome.IMPORTED, messages)
    session.commit()
    return CommitResult(
        trades, ttfs, created, added, [results[x.id] for x in item.lines if x.id in results]
    )


def _instrument_for(
    session: Session,
    line: ImportLine,
    decision: Decision,
    online: OnlineSearch | None,
    added: list[str],
) -> int:
    if decision.instrument_id is not None:
        instrument = session.get(Instrument, decision.instrument_id)
        if instrument is None or _pricing(session, instrument.id) is None:
            raise TransactionError("Valeur choisie inconnue ou sans cotation de référence")
        if instrument.isin is None and _isin_free(session, line.isin):
            instrument.isin = line.isin  # correspondance retenue pour les prochains imports
            session.add(instrument)
            session.commit()
        return instrument.id
    value = line.value
    if value.instrument_id is not None:
        return value.instrument_id
    if online is None:
        raise TransactionError("Recherche en ligne indisponible")
    isin = line.isin if _isin_free(session, line.isin) else None
    hit = referential.add_from_online(session, value.candidate, online, isin)
    added.append(f"{hit.name} ({hit.ticker})")
    value.instrument_id = hit.instrument_id
    return hit.instrument_id


def _isin_free(session: Session, isin: str) -> bool:
    return session.exec(select(Instrument.id).where(Instrument.isin == isin)).first() is None


def _write_trade(session: Session, line: ImportLine, account_id: int, instrument_id: int):
    mic = fortuneo.venue_mic(line.venue)
    listing = None
    if mic is not None:
        listing = session.exec(
            select(Listing).where(Listing.instrument_id == instrument_id, Listing.mic == mic)
        ).first()
    fx_rate = line.fx_rate
    main, divisor = major_currency(line.currency or "EUR")
    if main != "EUR" and fx_rate is None and line.gross_eur:
        # Taux illisible sur l'avis (ligne forcée) : celui qui donne le brut de l'avis
        fx_rate = (line.quantity * line.price / divisor / line.gross_eur).quantize(
            Decimal("0.000001")
        )
        line.warnings.append(f"Taux de change déduit du montant brut : {fx_rate}")
    return journal.create_trade(
        session,
        account_id,
        instrument_id,
        TradeKind(line.kind),
        line.executed_at,
        line.quantity,
        line.price,
        fees_eur=line.fees_eur or Decimal(0),
        fx_rate=fx_rate,
        net_eur=line.net_eur,
        gross_eur=line.gross_eur,
        currency=line.currency,  # devise de l'avis (un titre suédois acheté en € à Francfort)
        source=Source.FORTUNEO_PDF,
        source_ref=line.reference,
        listing_id=listing.id if listing else None,
        commit=False,
    )


def _ttf(line: ImportLine, account_id: int, instrument_id: int) -> Ttf:
    return Ttf(
        account_id=account_id,
        instrument_id=instrument_id,
        trade_date=line.trade_date,
        quantity=line.quantity,
        base_eur=line.ttf_base_eur,
        rate=line.ttf_rate,
        amount_eur=line.ttf_amount_eur,
        source=Source.FORTUNEO_PDF,
    )
