"""Lecture des avis PDF Fortuneo : avis d'opérations et avis récapitulatifs de TTF.

Format constaté sur des avis réels (voir docs/import.md) : PDF texte, une ligne par
information, une valeur annoncée par `¢ ACTION : NOM (ISIN)` (opérations) ou `¾ NOM (ISIN)`
(TTF), non répétée quand ses opérations continuent ; opérations pas triées par heure.

Rien n'est importé en silence : un champ manquant ou un contrôle de cohérence en échec
ajoute un « problème » à l'opération, qui sera « à vérifier » dans l'aperçu. Les données
personnelles (nom, adresse) sont ignorées ; seul le numéro de compte est retenu.
"""

import io
import re
from dataclasses import dataclass, field
from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation
from enum import StrEnum

from stock_screener.domain.enums import AccountKind, TradeKind
from stock_screener.domain.positions import PARIS
from stock_screener.referential.normalize import is_isin

CENT = Decimal("0.01")


class AvisKind(StrEnum):
    OPERATIONS = "OPERATIONS"
    TTF = "TTF"
    UNKNOWN = "UNKNOWN"


@dataclass
class ParsedOperation:
    isin: str
    name: str
    reference: str
    trade_date: date
    exec_time: time | None = None
    kind: TradeKind | None = None
    execution: str | None = None  # « Exécution unique », « Exécution fractionnée »
    modality: str | None = None  # « Limité », « Au marché »
    venue: str | None = None  # « EURONEXT PARIS », « FRANCFORT »…
    quantity: Decimal | None = None
    price: Decimal | None = None
    currency: str | None = None
    fx_rate: Decimal | None = None  # unités de devise pour 1 €
    gross_eur: Decimal | None = None
    fees_eur: Decimal = Decimal(0)
    fee_lines: list[str] = field(default_factory=list)
    net_eur: Decimal | None = None
    problems: list[str] = field(default_factory=list)

    @property
    def executed_at(self) -> datetime | None:
        if self.exec_time is None:
            return None
        return datetime.combine(self.trade_date, self.exec_time, tzinfo=PARIS)


@dataclass
class ParsedTtf:
    isin: str
    name: str
    trade_date: date
    quantity: Decimal | None = None
    base_eur: Decimal | None = None
    rate: Decimal | None = None  # fraction : 0.004 pour 0,40 %
    amount_eur: Decimal | None = None
    problems: list[str] = field(default_factory=list)


@dataclass
class ParsedAvis:
    kind: AvisKind
    account_number: str | None = None
    account_kind: AccountKind | None = None
    operations: list[ParsedOperation] = field(default_factory=list)
    ttfs: list[ParsedTtf] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)


# --- Texte -----------------------------------------------------------------------------


def extract_text(data: bytes) -> str:
    """Texte de toutes les pages (pdfplumber), une ligne par ligne du document."""
    import pdfplumber  # import tardif : seulement à l'import

    with pdfplumber.open(io.BytesIO(data)) as pdf:
        return "\n".join(page.extract_text() or "" for page in pdf.pages)


def parse_pdf(data: bytes) -> ParsedAvis:
    try:
        text = extract_text(data)
    except Exception as exc:
        return ParsedAvis(AvisKind.UNKNOWN, problems=[f"PDF illisible : {exc}"])
    return parse_text(text)


_SPACES = str.maketrans({"\u00a0": " ", "\u202f": " ", "\u2009": " "})
_NUMBER = r"\d{1,3}(?: \d{3})*(?:,\d+)?|\d+(?:,\d+)?"


def french_number(text: str) -> Decimal:
    """« 1 175,40 » → Decimal('1175.40'). Espaces (insécables compris) et virgule."""
    cleaned = text.translate(_SPACES).replace(" ", "").replace(",", ".")
    try:
        return Decimal(cleaned)
    except InvalidOperation as exc:
        raise ValueError(f"Nombre illisible : {text!r}") from exc


def _currency(symbol: str) -> str:
    return "EUR" if symbol == "€" else symbol.upper()


# --- Lignes reconnues ------------------------------------------------------------------

_ACCOUNT = re.compile(r"VOTRE COMPTE (.+?) N° ?([0-9A-Z]+)")
# Puce d'un caractère (« ¢ », « ¾ » : '¾'.isalnum() est vrai, d'où \S plutôt que [^\w])
_VALUE = re.compile(r"^\S\s+(?:[A-ZÉÈ ]+\s*:\s*)?(?P<name>.+?)\s*\((?P<isin>[A-Z0-9]{12})\)\s*$")
_OPERATION = re.compile(r"^(?P<date>\d{2}-\d{2}-\d{4}) Référence (?P<ref>\S+)")
_SENS = re.compile(r"^(?P<time>\d{2}:\d{2}:\d{2}) Sens (?P<sens>.+)$")
_QTY_PRICE = re.compile(
    rf"^Quantité (?P<qty>{_NUMBER}) Cours (?P<price>{_NUMBER}) (?P<cur>€|[A-Za-z]{{3}})$"
)
_FX = re.compile(rf"^(?:Taux de change|Cours de change|Change)\D*(?P<rate>{_NUMBER})")
_GROSS = re.compile(rf"^Montant Brut (?P<amount>{_NUMBER}) €")
_NET = re.compile(rf"^Montant NET (?P<amount>{_NUMBER}) €")
_FEE = re.compile(rf"^(?P<label>[A-Za-zÀ-ÿ' ]+?) (?P<amount>{_NUMBER}) €$")
_TTF_DATE = re.compile(r"^(?P<date>\d{2}-\d{2}-\d{4}) (?P<label>.*(?:Taxe|TTF).*)$")
_TTF_QTY = re.compile(rf"Quantité compensée soumise à la TTF\s*:\s*(?P<v>{_NUMBER})")
_TTF_BASE = re.compile(rf"Montant global soumis à la TTF\s*:\s*(?P<v>{_NUMBER})")
_TTF_RATE = re.compile(rf"Taux de TTF\s*:\s*(?P<v>{_NUMBER})\s*%")
_TTF_AMOUNT = re.compile(rf"Montant de la TTF\s*:\s*(?P<v>{_NUMBER})")


def _date(text: str) -> date:
    return datetime.strptime(text, "%d-%m-%Y").date()


def detect(text: str) -> AvisKind:
    head = " ".join(text.translate(_SPACES).upper().split()[:30])
    if "TAXE SUR LES" in head and "TRANSACTIONS FINANCIERES" in head:
        return AvisKind.TTF
    if "AVIS D'OPÉRATIONS" in head or "AVIS D'OPERATIONS" in head:
        return AvisKind.OPERATIONS
    return AvisKind.UNKNOWN


def parse_text(text: str) -> ParsedAvis:
    avis = ParsedAvis(detect(text))
    if avis.kind is AvisKind.UNKNOWN:
        avis.problems.append("Type d'avis non reconnu (ni opérations, ni TTF) : ignoré")
        return avis

    lines = [" ".join(line.translate(_SPACES).split()) for line in text.splitlines()]
    value: tuple[str, str] | None = None  # (nom, ISIN) en cours : suit d'une page à l'autre
    operation: ParsedOperation | None = None
    ttf: ParsedTtf | None = None

    for line in lines:
        if not line:
            continue
        if avis.account_number is None and (m := _ACCOUNT.search(line)):
            avis.account_number = m.group(2)
            avis.account_kind = AccountKind.PEA if "PEA" in m.group(1) else AccountKind.CTO
            continue
        if (m := _VALUE.match(line)) and is_isin(m.group("isin")):
            value = (m.group("name").strip(), m.group("isin"))
            continue

        if avis.kind is AvisKind.OPERATIONS:
            if m := _OPERATION.match(line):
                if value is None:
                    avis.problems.append(f"Opération {m.group('ref')} sans valeur : ignorée")
                    operation = None
                    continue
                operation = ParsedOperation(
                    isin=value[1], name=value[0], reference=m.group("ref"),
                    trade_date=_date(m.group("date")),
                )  # fmt: skip
                avis.operations.append(operation)
            elif operation is not None:
                _operation_line(operation, line)
        else:
            if (m := _TTF_DATE.match(line)) and value is not None:
                ttf = ParsedTtf(isin=value[1], name=value[0], trade_date=_date(m.group("date")))
                avis.ttfs.append(ttf)
            elif ttf is not None:
                _ttf_line(ttf, line)

    if avis.account_number is None:
        avis.problems.append("Numéro de compte introuvable")
    for op in avis.operations:
        check_operation(op)
    for t in avis.ttfs:
        check_ttf(t)
    if not avis.operations and not avis.ttfs:
        avis.problems.append("Aucune opération lue dans cet avis")
    return avis


def _operation_line(op: ParsedOperation, line: str) -> None:
    if op.net_eur is not None:
        return  # opération terminée : la suite est du texte légal
    if m := _SENS.match(line):
        op.exec_time = time.fromisoformat(m.group("time"))
        sens, _, execution = m.group("sens").partition(" - ")
        if sens.lower().startswith("achat"):
            op.kind = TradeKind.BUY
        elif sens.lower().startswith("vente"):
            op.kind = TradeKind.SELL
        else:
            op.problems.append(f"Sens non reconnu : {sens!r}")
        op.execution = execution or None
    elif line.startswith("Modalité "):
        op.modality = line.removeprefix("Modalité ")
    elif line.startswith("Lieu d'exécution "):
        op.venue = line.removeprefix("Lieu d'exécution ")
    elif line.startswith("Marché "):
        pass
    elif m := _QTY_PRICE.match(line):
        op.quantity = french_number(m.group("qty"))
        op.price = french_number(m.group("price"))
        op.currency = _currency(m.group("cur"))
    elif m := _FX.match(line):
        op.fx_rate = french_number(m.group("rate"))
    elif m := _GROSS.match(line):
        op.gross_eur = french_number(m.group("amount"))
    elif m := _NET.match(line):
        op.net_eur = french_number(m.group("amount"))
    elif op.gross_eur is not None and (m := _FEE.match(line)):
        # Entre le brut et le net : courtage, commissions, frais divers…
        op.fees_eur += french_number(m.group("amount"))
        op.fee_lines.append(line)


def _ttf_line(t: ParsedTtf, line: str) -> None:
    if m := _TTF_QTY.search(line):
        t.quantity = french_number(m.group("v"))
    elif m := _TTF_BASE.search(line):
        t.base_eur = french_number(m.group("v"))
    elif m := _TTF_RATE.search(line):
        t.rate = french_number(m.group("v")) / 100
    elif m := _TTF_AMOUNT.search(line):
        t.amount_eur = french_number(m.group("v"))


# --- Contrôles de cohérence ------------------------------------------------------------


def check_operation(op: ParsedOperation) -> None:
    missing = [
        label
        for label, value in (
            ("heure et sens", op.kind and op.exec_time),
            ("quantité et cours", op.quantity),
            ("montant brut", op.gross_eur),
            ("montant net", op.net_eur),
        )
        if not value
    ]
    if missing:
        op.problems.append("Champs manquants : " + ", ".join(missing))
        return
    if op.currency != "EUR" and op.fx_rate is None:
        op.problems.append(f"Cours en {op.currency} sans taux de change lisible")
        return
    expected_gross = op.quantity * op.price / (op.fx_rate or 1)
    tolerance = CENT if op.fx_rate is None else Decimal("0.05")
    if abs(expected_gross - op.gross_eur) > tolerance:
        op.problems.append(
            f"Quantité x cours = {expected_gross:.2f} €, montant brut {op.gross_eur} €"
        )
    expected_net = (
        op.gross_eur + op.fees_eur if op.kind is TradeKind.BUY else op.gross_eur - op.fees_eur
    )
    if abs(expected_net - op.net_eur) > CENT:
        op.problems.append(
            f"Brut {'+' if op.kind is TradeKind.BUY else '-'} frais = {expected_net} €, "
            f"montant net {op.net_eur} €"
        )


def check_ttf(t: ParsedTtf) -> None:
    if None in (t.quantity, t.base_eur, t.rate, t.amount_eur):
        t.problems.append("Champs manquants dans la TTF")
        return
    expected = t.base_eur * t.rate
    if abs(expected - t.amount_eur) > CENT:
        t.problems.append(f"Assiette x taux = {expected:.2f} €, TTF {t.amount_eur} €")


# --- Places d'exécution ----------------------------------------------------------------

VENUES = {
    "EURONEXT PARIS": "XPAR",
    "EURONEXT AMSTERDAM": "XAMS",
    "EURONEXT BRUXELLES": "XBRU",
    "EURONEXT BRUSSELS": "XBRU",
    "EURONEXT LISBONNE": "XLIS",
    "EURONEXT LISBON": "XLIS",
    "EURONEXT MILAN": "MTAA",
    "EURONEXT DUBLIN": "XMSM",
    "OSLO": "XOSL",
    "FRANCFORT": "XFRA",
    "XETRA": "XETR",
    "LONDRES": "XLON",
    "MADRID": "XMAD",
    "SUISSE": "XSWX",
    "ZURICH": "XSWX",
    "STOCKHOLM": "XSTO",
    "NASDAQ": "XNAS",
    "NYSE": "XNYS",
    "TORONTO": "XTSE",
}


def venue_mic(venue: str | None) -> str | None:
    return VENUES.get((venue or "").upper().strip())
