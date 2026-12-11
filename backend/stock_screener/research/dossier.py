"""Dossier d'une valeur pour l'analyse IA : texte Markdown compact (fonction pure, testée).

Le modèle ne voit que ce dossier : tous les chiffres y sont **déjà calculés** (ratios,
multiples, écarts), le modèle n'a pas à compter. Ordre des sections :
1. identité ; 2. marché (cours, 52 semaines) ; 3. comptes, indicateurs, valorisation par
exercice ; 4. déclarations des dirigeants ; 5. titres des annonces des 6 mois ;
6. extraits des publications de résultats.

Budget : `MAX_CHARS` (~20 000 tokens à ~3,5 caractères par token). Au-delà, on retire
d'abord les titres de presse les plus anciens, puis on raccourcit les extraits.
Pas de position personnelle (PRU, plus-value) : ce n'est pas un outil de conseil.

Voir docs/ia.md.
"""

from dataclasses import dataclass
from datetime import date, datetime
from zoneinfo import ZoneInfo

from stock_screener.domain.announcements import Category, InsiderSummary
from stock_screener.domain.currency import major_currency
from stock_screener.domain.market import Extreme

MAX_CHARS = 70_000
MIN_DOCUMENT_CHARS = 1_500  # un extrait n'est pas raccourci en dessous
PARIS = ZoneInfo("Europe/Paris")
MINUS = "\u2212"  # signe moins typographique

PROFILE_LABELS = {"industrial": "industriel", "financial": "financier (banque ou assurance)"}

# Libellés (mêmes que l'écran, frontend/src/lib/research.ts)
LABELS = {
    "revenue": "Chiffre d'affaires",
    "ebitda": "EBITDA",
    "ebit": "Résultat opérationnel",
    "net_income": "Résultat net part du groupe",
    "operating_cash_flow": "Flux de trésorerie d'exploitation",
    "capex": "Investissements (capex)",
    "free_cash_flow": "Free cash-flow",
    "net_debt": "Dette nette (hors loyers ; négative = trésorerie nette)",
    "total_debt": "Dette brute (loyers compris)",
    "leases": "dont dettes de loyers IFRS 16",
    "cash": "Trésorerie brute (déjà déduite dans la dette nette)",
    "equity": "Capitaux propres",
    "total_assets": "Total de bilan",
    "net_interest_income": "Marge nette d'intérêts",
    "dividends_paid": "Dividendes versés dans l'exercice",
    "revenue_growth": "Croissance du CA sur un an",
    "ebitda_margin": "Marge d'EBITDA",
    "ebit_margin": "Marge opérationnelle",
    "net_margin": "Marge nette",
    "net_debt_to_ebitda": "Dette nette / EBITDA",
    "fcf_conversion": "Free cash-flow / résultat net",
    "capex_to_revenue": "Investissements / CA",
    "roe": "ROE (résultat net / capitaux propres)",
    "equity_to_assets": "Capitaux propres / total de bilan",
    "eps": "Bénéfice par action",
    "payout": "Dividendes versés / résultat net",
    "market_cap": "Capitalisation boursière",
    "enterprise_value": "Valeur d'entreprise (capitalisation + dette nette)",
    "per": "PER (capitalisation / résultat net = cours / BPA)",
    "ev_to_ebitda": "VE / EBITDA",
    "fcf_yield": "Rendement free cash-flow (FCF / capitalisation)",
    "price_to_book": "Cours / actif net (capitalisation / capitaux propres)",
    "dividend_yield": "Rendement du dividende (dividendes versés / capitalisation)",
}
MULTIPLES = {"net_debt_to_ebitda", "per", "ev_to_ebitda", "price_to_book"}
AMOUNT_VALUATION = {"market_cap", "enterprise_value"}

CATEGORY_TITLES = [
    (Category.RESULTS, "Résultats et rapports financiers"),
    (Category.RELEASE, "Communiqués de la société"),
    (Category.PRESS, "Presse financière (titres seulement)"),
    (Category.SECURITY, "Vie du titre (droits de vote, seuils, rachats d'actions)"),
]
MAX_SECURITY_TITLES = 8  # dépôts répétitifs : les plus récents suffisent


# --- Entrées (remplies par research/ai.py) ---------------------------------------------


@dataclass(frozen=True)
class Row:
    key: str
    values: list[float | None]


@dataclass(frozen=True)
class Accounts:
    currency: str | None
    profile: str  # "industrial" | "financial"
    sector: str | None
    industry: str | None
    years: list[str]  # libellés d'exercice
    amounts: list[Row]
    ratios: list[Row]
    valuation: list[Row]
    valuation_current: dict[str, float | None]
    revenue_cagr: tuple[float, str, str] | None  # valeur, premier et dernier exercice
    not_applicable: list[str]
    source: str | None


@dataclass(frozen=True)
class Market:
    currency: str | None  # devise de cotation
    price: float
    as_of: datetime
    change_pct: float | None
    high_52w: Extreme | None
    low_52w: Extreme | None


@dataclass(frozen=True)
class Headline:
    category: Category
    published_at: datetime
    title: str
    detail: str | None  # média ou sous-type


@dataclass(frozen=True)
class Insider:
    published_at: datetime
    summary: InsiderSummary


@dataclass(frozen=True)
class Document:
    title: str
    published_at: datetime
    subtype: str | None
    pages: int | None
    text: str | None
    error: str | None


@dataclass(frozen=True)
class DossierInput:
    name: str
    isin: str | None
    ticker: str | None
    today: date
    accounts: Accounts | None  # None : pas de comptes
    market: Market | None  # None : pas de cours
    headlines: list[Headline]  # du plus récent au plus ancien
    insiders: list[Insider]
    documents: list[Document]


# --- Formats ---------------------------------------------------------------------------


def _num(x: float, digits: int = 1) -> str:
    text = f"{abs(x):,.{digits}f}".replace(",", " ").replace(".", ",")
    return f"{MINUS}{text}" if x < 0 else text


def amount(x: float | None, currency: str | None) -> str:
    if x is None:
        return "n.d."
    a = abs(x)
    div, unit = (1e9, " Md") if a >= 1e9 else (1e6, " M") if a >= 1e6 else (1, "")
    return f"{_num(x / div)}{unit} {currency or ''}".rstrip()


def pct(x: float, signed: bool = False) -> str:
    text = f"{_num(x * 100)} %"
    return f"+{text}" if signed and x >= 0 else text


def price(x: float, currency: str | None) -> str:
    major, divisor = major_currency(currency) if currency else ("", 1)
    return f"{_num(x / divisor, 2)} {major}".rstrip()


def ratio(key: str, x: float | None, currency: str | None) -> str:
    if x is None:
        return "n.s."
    if key in MULTIPLES:
        return f"{_num(x)}x"
    if key == "eps":
        return f"{_num(x, 2)} {currency or ''}".rstrip()
    return pct(x, signed=key == "revenue_growth")


def _day(moment: datetime | date) -> str:
    if isinstance(moment, datetime):
        moment = moment.astimezone(PARIS).date()
    return moment.strftime("%d/%m/%Y")


# --- Sections --------------------------------------------------------------------------


def _identity(d: DossierInput) -> str:
    lines = [f"# Dossier : {d.name}" + (f" ({d.ticker})" if d.ticker else "")]
    facts = [f"Date du jour : {_day(d.today)}"]
    if d.isin:
        facts.append(f"ISIN : {d.isin}")
    if d.accounts:
        a = d.accounts
        sector = " · ".join(x for x in (a.sector, a.industry) if x)
        if sector:
            facts.append(f"Secteur : {sector}")
        facts.append(f"Profil : {PROFILE_LABELS.get(a.profile, a.profile)}")
    lines.append(". ".join(facts) + ".")
    lines.append(
        "Données issues de l'application : comptes annuels Yahoo Finance (définitions "
        "standardisées, qui peuvent différer légèrement de celles publiées par la société), "
        "cours de Bourse, informations réglementées (info-financiere.gouv.fr), presse "
        "(Google Actualités, Yahoo), déclarations des dirigeants (AMF)."
    )
    return "\n".join(lines)


def _market(d: DossierInput) -> str:
    m = d.market
    if m is None:
        return "## Marché\nPas de cours en cache pour cette valeur."
    lines = ["## Marché"]
    change = f", variation du jour {pct(m.change_pct, signed=True)}" if m.change_pct else ""
    when = m.as_of.astimezone(PARIS).strftime("%d/%m/%Y %H:%M")
    lines.append(f"- Dernier cours : {price(m.price, m.currency)} (au {when}){change}")
    if m.high_52w:
        gap = m.price / m.high_52w.price - 1 if m.high_52w.price else None
        gap_text = f" ; écart du cours au plus haut : {pct(gap)}" if gap is not None else ""
        lines.append(
            f"- Plus haut sur 52 semaines : {price(m.high_52w.price, m.currency)} "
            f"le {_day(m.high_52w.day)}{gap_text}"
        )
    if m.low_52w:
        lines.append(
            f"- Plus bas sur 52 semaines : {price(m.low_52w.price, m.currency)} "
            f"le {_day(m.low_52w.day)}"
        )
    return "\n".join(lines)


def _table(header: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(r) + " |" for r in rows]
    return "\n".join(lines)


def _accounts(d: DossierInput) -> str:
    a = d.accounts
    if a is None or not a.years:
        return "## Comptes annuels\nAucun compte annuel disponible pour cette valeur."
    cur = a.currency
    out = [
        f"## Comptes annuels (en {cur or 'devise inconnue'}, exercices du plus ancien au "
        "plus récent)",
        _table(
            ["Poste", *a.years],
            [[LABELS.get(r.key, r.key), *(amount(v, cur) for v in r.values)] for r in a.amounts],
        ),
        "",
        "## Indicateurs",
        _table(
            ["Indicateur", *a.years],
            [
                [LABELS.get(r.key, r.key), *(ratio(r.key, v, cur) for v in r.values)]
                for r in a.ratios
            ],
        ),
    ]
    if a.revenue_cagr:
        value, first, last = a.revenue_cagr
        out.append(f"Croissance annuelle moyenne du CA : {pct(value, True)} ({first} → {last}).")

    def show(key: str, v: float | None) -> str:
        return amount(v, cur) if key in AMOUNT_VALUATION else ratio(key, v, cur)

    out += [
        "",
        "## Valorisation",
        "Par exercice : au cours de clôture de Bourse à la date de clôture des comptes. "
        "« Actuel » : au dernier cours, avec les comptes du dernier exercice publié.",
        _table(
            ["Multiple", *a.years, "Actuel"],
            [
                [
                    LABELS.get(r.key, r.key),
                    *(show(r.key, v) for v in r.values),
                    show(r.key, a.valuation_current.get(r.key)),
                ]
                for r in a.valuation
            ],
        ),
        "n.d. : non disponible ; n.s. : non significatif (perte, dénominateur nul ou négatif, "
        "cours manquant).",
    ]
    if a.not_applicable:
        labels = ", ".join(LABELS.get(k, k) for k in a.not_applicable)
        out.append(f"Non applicable pour ce profil : {labels}.")
    return "\n".join(out)


def _insiders(d: DossierInput) -> str:
    if not d.insiders:
        return "## Déclarations des dirigeants (6 derniers mois)\nAucune déclaration."
    lines = ["## Déclarations des dirigeants (6 derniers mois)"]
    kinds = {"buy": "Achat", "sell": "Vente", "mixed": "Achats et ventes"}
    for item in d.insiders:
        s = item.summary
        parts = [kinds.get(s.kind, ", ".join(s.natures) or "Opération")]
        if s.volume:
            parts.append(f"{_num(s.volume, 0)} titres")
        if s.amount:
            avg = f" (cours moyen {price(s.average_price, s.currency)})" if s.average_price else ""
            parts.append(f"{amount(s.amount, s.currency)}{avg}")
        who = f" — {s.person}" if s.person else ""
        lines.append(f"- {_day(item.published_at)} : {' · '.join(parts)}{who}")
    return "\n".join(lines)


def _headlines(items: list[Headline]) -> str:
    lines = ["## Annonces des 6 derniers mois (titres, du plus récent au plus ancien)"]
    for category, title in CATEGORY_TITLES:
        chosen = [h for h in items if h.category is category]
        if category is Category.SECURITY:
            chosen = chosen[:MAX_SECURITY_TITLES]
        lines.append(f"### {title}")
        if not chosen:
            lines.append("Aucune.")
        for h in chosen:
            detail = f" ({h.detail})" if h.detail else ""
            lines.append(f"- {_day(h.published_at)} : {h.title}{detail}")
    return "\n".join(lines)


def _documents(docs: list[Document], limit: int | None) -> str:
    lines = ["## Publications de résultats (extraits du début des documents)"]
    if not docs:
        lines.append("Aucune publication de résultats sur la période.")
    for doc in docs:
        sub = f" — {doc.subtype}" if doc.subtype else ""
        lines.append(f"### {_day(doc.published_at)} : {doc.title}{sub}")
        if doc.text:
            text = doc.text
            if limit is not None and len(text) > limit:
                text = text[:limit].rstrip() + "\n[…]"
            lines.append(text)
        else:
            lines.append(f"Texte indisponible ({doc.error or 'document non lu'}).")
    return "\n".join(lines)


def build(d: DossierInput, max_chars: int = MAX_CHARS) -> str:
    """Dossier complet, dans la limite de `max_chars` caractères."""
    head = [_identity(d), _market(d), _accounts(d), _insiders(d)]
    headlines = list(d.headlines)

    def assemble(items: list[Headline], doc_limit: int | None) -> str:
        return "\n\n".join([*head, _headlines(items), _documents(d.documents, doc_limit)]) + "\n"

    text = assemble(headlines, None)
    # 1. titres de presse les plus anciens
    while len(text) > max_chars:
        oldest_press = next(
            (
                i
                for i in range(len(headlines) - 1, -1, -1)
                if headlines[i].category is Category.PRESS
            ),
            None,
        )
        if oldest_press is None:
            break
        del headlines[oldest_press]
        text = assemble(headlines, None)
    # 2. extraits des publications, raccourcis ensemble
    if len(text) > max_chars and d.documents:
        longest = max(len(doc.text or "") for doc in d.documents)
        excess = len(text) - max_chars
        limit = max(MIN_DOCUMENT_CHARS, longest - excess // len(d.documents) - 50)
        text = assemble(headlines, limit)
        while len(text) > max_chars and limit > MIN_DOCUMENT_CHARS:
            limit = max(MIN_DOCUMENT_CHARS, int(limit * 0.8))
            text = assemble(headlines, limit)
    return text
