"""Annonces : classement, doublons, filtre de la presse, déclarations des dirigeants.

Python pur, testé. Les sources sont dans `providers/` ; le cache et l'API dans
`research/announcements.py`. Voir docs/annonces.md.
"""

import re
from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from stock_screener.providers.news import Article, Filing
from stock_screener.referential.normalize import normalize


class Category(StrEnum):
    RESULTS = "RESULTS"  # résultats, chiffre d'affaires, rapports financiers
    RELEASE = "RELEASE"  # autres communiqués de la société
    PRESS = "PRESS"  # articles de presse
    SECURITY = "SECURITY"  # vie du titre : droits de vote, seuils, rachats d'actions
    INSIDER = "INSIDER"  # déclarations des dirigeants (AMF)


# --- Informations réglementées ---------------------------------------------------------

# Sous-types officiels (info-financiere.gouv.fr), comparés après `normalize`
_RESULTS_SUBTYPES = {
    "rapports financiers et d audit annuels",
    "rapports financiers et d audit semestriels examens reduits",
    "information financiere trimestrielle",
}
_SECURITY_SUBTYPES = {
    "total du nombre de droits de vote et du capital",
    "decision de franchissement de seuil",
    "acquisition ou cession des actions de l emetteur",
    "information sur contrat de liquidite",
    "modification des droits attaches aux categories d actions",
    "vie du titre modifications des droits attaches aux actions",
}
# Un communiqué (information privilégiée…) qui parle de résultats ou d'activité
_RESULTS_WORDS = re.compile(
    r"\b(resultats?|results?|chiffre d affaires|revenues?|sales|ventes du|"
    r"trimestr\w*|quarter\w*|semestr\w*|half year|full year|annual results|"
    r"activite du|ebitda|guidance|"
    # période abrégée suivie de l'année : « S1 2026 », « 9M 2026 », « T3 2026 », « Q3 2026 »
    r"(s|h)[12] (19|20)\d\d|9m (19|20)\d\d|(t|q)[1-4] (19|20)\d\d)\b"
)
_NOT_RESULTS = re.compile(r"\b(assemblee generale|general meeting|mise a disposition)\b")
# Communiqué qui relève de la vie du titre, quel que soit son sous-type
_SECURITY_WORDS = re.compile(
    r"\b(actions propres|own shares|rachat d actions|share buy ?back|buyback|"
    r"contrat de liquidite|liquidity contract|droits de vote|voting rights|"
    r"franchissement de seuil)"
)


def classify_filing(subtype: str, title: str) -> Category:
    sub = normalize(subtype)
    if sub in _SECURITY_SUBTYPES:
        return Category.SECURITY
    if sub in _RESULTS_SUBTYPES:
        return Category.RESULTS
    text = normalize(title)
    if _SECURITY_WORDS.search(text):
        return Category.SECURITY
    if _RESULTS_WORDS.search(text) and not _NOT_RESULTS.search(text):
        return Category.RESULTS
    return Category.RELEASE


@dataclass(frozen=True)
class MergedFiling:
    """Un dépôt, en français de préférence, avec le lien de l'autre langue s'il existe."""

    filing: Filing
    category: Category
    alt_url: str | None  # version anglaise


def merge_languages(filings: list[Filing]) -> list[MergedFiling]:
    """Regroupe les versions française et anglaise d'un même dépôt.

    Même dépôt = même instant (à la minute) et même sous-type. On garde le français,
    avec un lien vers l'anglais ; un dépôt dans une seule langue est gardé tel quel.
    """
    groups: dict[tuple, list[Filing]] = {}
    for f in sorted(filings, key=lambda f: (f.published_at, f.external_id)):
        key = (f.published_at.replace(second=0, microsecond=0), normalize(f.subtype_label))
        groups.setdefault(key, []).append(f)
    out = []
    for group in groups.values():
        fr = [f for f in group if f.language == "fr"]
        en = [f for f in group if f.language == "en"]
        other = [f for f in group if f.language not in ("fr", "en")]
        for i, f in enumerate(fr):
            alt = en[i].url if i < len(en) else None
            out.append(MergedFiling(f, classify_filing(f.subtype_label, f.title), alt))
        for f in en[len(fr) :] + other:
            out.append(MergedFiling(f, classify_filing(f.subtype_label, f.title), None))
    out.sort(key=lambda m: m.filing.published_at, reverse=True)
    return out


# --- Presse ----------------------------------------------------------------------------

# Médias pour investisseurs gardés (comparés après `normalize`, début du nom du média).
# Les autres sont écartés : sites d'articles à la chaîne, presse généraliste, agrégateurs.
INVESTOR_MEDIA = (
    "les echos",
    "investir",
    "boursier com",
    "bfm bourse",
    "bfm business",
    "tradingsat",
    "zonebourse",
    "marketscreener",
    "boursorama",
    "abc bourse",
    "le revenu",
    "l agefi",
    "agefi",
    "cercle finance",
    "option finance",
    "aof",
    "capital",
    "investing com",
    "le journal des finances",
    "mieux vivre votre argent",
    "la tribune",
    "challenges",
    "le figaro bourse",
    "reuters",
    "bloomberg",
    "financial times",
    "the wall street journal",
    "wsj",
    "barron s",
    "marketwatch",
    "morningstar",
    "investor s business daily",
    "cnbc",
)
# Pages de cours, forums, fiches valeur : pas des articles
_NOT_ARTICLE = re.compile(
    r"\b(cours action|cotation bourse|cours de bourse|forum|cours en temps reel)\b"
)


def is_investor_media(publisher: str | None) -> bool:
    name = normalize(publisher or "")
    return any(name == m or name.startswith(f"{m} ") for m in INVESTOR_MEDIA)


def mentions(title: str, name: str) -> bool:
    """Le nom recherché apparaît dans le titre (mots entiers, sans accents ni casse)."""
    wanted = normalize(name)
    return bool(wanted) and f" {wanted} " in f" {normalize(title)} "


def filter_press(articles: list[Article], name: str) -> list[Article]:
    """Médias pour investisseurs, nom dans le titre, sans pages de cours ni doublons."""
    kept: dict[str, Article] = {}
    for a in sorted(articles, key=lambda a: a.published_at):
        if not is_investor_media(a.publisher) or not mentions(a.title, name):
            continue
        if _NOT_ARTICLE.search(normalize(a.title)):
            continue
        key = normalize(a.title)
        if key not in kept:  # même titre repris par plusieurs flux : le plus ancien
            kept[key] = a
    return sorted(kept.values(), key=lambda a: a.published_at, reverse=True)


# Mots retirés du nom de la valeur pour la recherche de presse
_LEGAL = {
    "sa", "se", "nv", "n v", "plc", "ag", "inc", "corp", "ltd", "group", "groupe", "holding",
    "holdings", "act a", "act", "cie", "sca", "s a", "spa",
}  # fmt: skip


def press_name(instrument_name: str) -> str:
    """Nom recherché dans la presse : « VEOLIA ENVIRON. » → « VEOLIA »,
    « Nebius Group N.V. » → « Nebius », « BNP PARIBAS ACT.A » → « BNP PARIBAS »."""
    words = instrument_name.replace(",", " ").split()
    kept: list[str] = []
    for i, word in enumerate(words):
        if i > 0 and (word.endswith(".") or normalize(word) in _LEGAL):
            break  # abréviation ou forme juridique : la suite n'est plus le nom
        kept.append(word)
    return " ".join(kept) or instrument_name.strip()


# --- Déclarations des dirigeants -------------------------------------------------------


class TradeKind(StrEnum):
    BUY = "buy"
    SELL = "sell"
    OTHER = "other"


@dataclass(frozen=True)
class InsiderTrade:
    nature: str  # libellé de la déclaration : « Acquisition », « Cession », « Souscription »…
    trade_date: date | None
    price: float | None
    volume: float | None
    currency: str | None
    instrument: str | None  # « Action », « Option »…
    # Liée à un plan d'options ou d'actions gratuites / de performance
    plan: bool | None = None

    @property
    def kind(self) -> TradeKind:
        """Achat : acquisition à prix positif, hors plan (une attribution gratuite d'actions
        de performance n'est pas un achat). Vente : toute cession."""
        n = normalize(self.nature)
        if n.startswith("acquisition") or n.startswith("achat"):
            if self.price and self.price > 0 and not self.plan:
                return TradeKind.BUY
            return TradeKind.OTHER
        if n.startswith("cession") or n.startswith("vente"):
            return TradeKind.SELL
        return TradeKind.OTHER


@dataclass(frozen=True)
class Declaration:
    person: str | None  # nom et fonction, tels que déclarés
    trades: list[InsiderTrade]


_MONTHS = {
    m: i
    for i, m in enumerate(
        (
            "janvier", "fevrier", "mars", "avril", "mai", "juin", "juillet", "aout",
            "septembre", "octobre", "novembre", "decembre",
        ),
        start=1,
    )
}  # fmt: skip
_CURRENCIES = {"euro": "EUR", "eur": "EUR", "dollar": "USD", "usd": "USD", "gbp": "GBP"}


def _french_date(text: str) -> date | None:
    m = re.match(r"\s*(\d{1,2})\s+(\S+)\s+(\d{4})", normalize(text))
    if not m or m.group(2) not in _MONTHS:
        return None
    try:
        return date(int(m.group(3)), _MONTHS[m.group(2)], int(m.group(1)))
    except ValueError:
        return None


def _number(text: str) -> float | None:
    t = re.sub("[\\s\u00a0\u202f]", "", text)
    if "," in t and "." not in t:
        t = t.replace(",", ".")
    t = t.replace(",", "")
    try:
        return float(t)
    except ValueError:
        return None


def _field(block: str, label: str) -> str | None:
    m = re.search(rf"{label}\s*:\s*(.+)", block)
    return m.group(1).strip() if m else None


def parse_declaration(text: str) -> Declaration:
    """Analyse le texte d'une déclaration AMF (formulaire de l'article L.621-18-2)."""
    person = None
    m = re.search(r"ETROITEMENT\s+LIEE\s*:\s*(.+?)\s*(?:NOTIFICATION|COORDONNEES)", text, re.S)
    if m:
        person = " ".join(m.group(1).split())
    trades = []
    for block in re.split(r"DETAIL DE LA TRANSACTION", text)[1:]:
        nature = _field(block, "NATURE DE LA TRANSACTION")
        if not nature:
            continue
        # Prix et volume agrégés de la transaction (sinon ceux de la première opération)
        agg = block.split("INFORMATIONS AGREGEES", 1)[-1]
        price_text = _field(agg, "PRIX") or _field(block, "PRIX UNITAIRE") or ""
        pm = re.match("([\\d\\s\u00a0.,]+)\\s*([A-Za-z]+)?", price_text)
        price = _number(pm.group(1)) if pm else None
        currency = _CURRENCIES.get((pm.group(2) or "").lower()) if pm and pm.group(2) else None
        volume_text = _field(agg, "VOLUME")
        plan_text = re.search(r"ACTIONS GRATUITES OU DE PERFORMANCES\s*:\s*(OUI|NON)", block)
        trades.append(
            InsiderTrade(
                nature=nature,
                trade_date=_french_date(_field(block, "DATE DE LA TRANSACTION") or ""),
                price=price,
                volume=_number(volume_text) if volume_text else None,
                currency=currency,
                instrument=_field(block, "DESCRIPTION DE L.INSTRUMENT FINANCIER"),
                plan=(plan_text.group(1) == "OUI") if plan_text else None,
            )
        )
    return Declaration(person, trades)


@dataclass(frozen=True)
class InsiderSummary:
    """Résumé d'une déclaration pour l'affichage."""

    person: str | None
    kind: str  # "buy", "sell", "mixed" (achats et ventes), "other"
    natures: list[str]  # libellés distincts, dans l'ordre
    volume: float | None  # titres, toutes transactions
    amount: float | None  # prix x volume, transactions avec un prix > 0
    average_price: float | None
    currency: str | None
    first_date: date | None
    last_date: date | None
    instrument: str | None  # si toutes les transactions portent sur le même instrument


def summarize(person: str | None, trades: list[InsiderTrade]) -> InsiderSummary:
    kinds = {t.kind for t in trades}
    if kinds == {TradeKind.BUY}:
        kind = "buy"
    elif kinds == {TradeKind.SELL}:
        kind = "sell"
    elif {TradeKind.BUY, TradeKind.SELL} <= kinds:
        kind = "mixed"
    else:
        kind = "other"
    natures = list(dict.fromkeys(t.nature for t in trades))
    volumes = [t.volume for t in trades if t.volume is not None]
    priced = [t for t in trades if t.price and t.volume]
    amount = sum(t.price * t.volume for t in priced) if priced else None
    priced_volume = sum(t.volume for t in priced) if priced else 0
    dates = sorted(t.trade_date for t in trades if t.trade_date)
    instruments = {t.instrument for t in trades}
    currencies = {t.currency for t in priced if t.currency}
    return InsiderSummary(
        person=person,
        kind=kind,
        natures=natures,
        volume=sum(volumes) if volumes else None,
        amount=amount,
        average_price=amount / priced_volume if amount and priced_volume else None,
        currency=currencies.pop() if len(currencies) == 1 else None,
        first_date=dates[0] if dates else None,
        last_date=dates[-1] if dates else None,
        instrument=instruments.pop() if len(instruments) == 1 else None,
    )
