"""Avis Fortuneo **synthétiques** : même mise en page que le texte extrait des vrais avis
(pdfplumber), avec un titulaire, une adresse et un compte inventés.

Ne jamais mettre de vrai avis dans le dépôt (nom, adresse, numéro de compte).
"""

ACCOUNT = "00099999999"

HEADER = """{title}
M CLIENT EXEMPLE
Au {day} 1 RUE DE L'EXEMPLE
75000 PARIS
VOTRE COMPTE {kind} N° {account} M CLIENT EXEMPLE
"""

OPS_TABLE = """Date
Désignation Débit Crédit
opération
"""

TTF_TABLE = """Date Récapitulatif par valeur de la Débit Crédit
Opération Taxe sur les Transactions Financières (TTF) € €
"""

FOOTER = """Sous réserve de bonne fin.
Lorsqu'elle s'applique, l'exonération de TVA relève de l'article 261 C du CGI.
Conformément à l'article 314-89 du règlement général de l'AMF, vous pouvez obtenir auprès
du prestataire ayant effectué le présent compte-rendu :
- le détail de chaque tranche en cas d'exécution fractionnée,
Duplicata Internet
Page {page}/{pages}
Fortuneo est une marque commerciale d'Arkéa Direct Bank. Arkéa Direct Bank, Société Anonyme
à Directoire et Conseil de Surveillance
au capital de 89 198 952 euros. RCS Nanterre 384 288 890.
"""


def value(name: str, isin: str, bullet: str = "¢ ACTION : ") -> str:
    return f"{bullet}{name} ({isin})\n"


def operation(
    day: str,
    ref: str,
    time: str,
    sens: str,
    qty: str,
    price: str,
    gross: str,
    fees: str = "3,88",
    net: str | None = None,
    venue: str = "EURONEXT PARIS",
    currency: str = "€",
    fx_line: str = "",
    execution: str = "Exécution unique",
) -> str:
    net_line = f"Montant NET {net} € {net} €\n" if net is not None else ""
    return (
        f"{day} Référence {ref}\n"
        f"{time} Sens {sens} comptant - {execution}\n"
        "Modalité Au marché\n"
        "Marché Comptant\n"
        f"Lieu d'exécution {venue}\n"
        f"Quantité {qty} Cours {price} {currency}\n"
        f"{fx_line}"
        f"Montant Brut {gross} €\n"
        f"Courtage et Commission {fees} €\n"
        f"{net_line}"
    )


def ops_avis(*pages: str, kind: str = "PEA", day: str = "20 novembre 2026") -> str:
    """Un avis d'opérations : chaque argument est le corps d'une page."""
    out = []
    for i, body in enumerate(pages, 1):
        out.append(
            HEADER.format(title="AVIS D'OPÉRATIONS", day=day, kind=kind, account=ACCOUNT)
            + OPS_TABLE
            + body
            + FOOTER.format(page=i, pages=len(pages))
        )
    return "\n".join(out)


def ttf_block(name: str, isin: str, day: str, qty: str, base: str, amount: str) -> str:
    return (
        value(name, isin, bullet="¾ ")
        + f"{day} Prélèvement TTF\n"
        + f"Quantité compensée soumise à la TTF : {qty}\n"
        + f"Montant global soumis à la TTF : {base} €\n"
        + "Taux de TTF : 0,40 %\n"
        + f"Montant de la TTF: {amount}\n"
    )


def ttf_avis(*blocks: str, kind: str = "PEA") -> str:
    return (
        HEADER.format(
            title="AVIS RECAPITULATIF DE LA TAXE SUR LES\nTRANSACTIONS FINANCIERES",
            day="20 novembre 2026",
            kind=kind,
            account=ACCOUNT,
        )
        + TTF_TABLE
        + "".join(blocks)
        + "La Taxe sur les Transactions Financières est appliquée conformément à l'article 235 "
        "ter ZD du code général des impôts.\n" + FOOTER.format(page=1, pages=1)
    )


EL = ("ESSILORLUXOTTICA", "FR0000121667")
ASML = ("ASML HOLDING", "NL0010273215")
SIVERS = ("SIVERS SEMICONDUCTORS", "SE0003917798")
APPLE = ("APPLE INC", "US0378331005")

# Achat d'EssilorLuxottica (avec TTF le même jour) et vente d'ASML, sur deux pages.
# La 2ᵉ page continue ASML sans répéter la valeur ; les opérations ne sont pas triées par heure.
TWO_PAGES = ops_avis(
    value(*EL)
    + operation("20-11-2026", "00F0000000010101", "16:49:47", "Achat", "6", "175,10",
                "1 050,60", "3,68", "1 054,28")
    + value(*ASML)
    + operation("20-11-2026", "00F0000000030101", "11:12:34", "Vente", "1", "1 175,40",
                "1 175,40", "4,11", "1 171,29", venue="EURONEXT AMSTERDAM"),
    operation("20-11-2026", "00F0000000020101", "09:05:00", "Vente", "2", "1 170,00",
              "2 340,00", "8,19", "2 331,81", venue="EURONEXT AMSTERDAM"),
)  # fmt: skip

EL_TTF = ttf_avis(ttf_block(*EL, "20-11-2026", "6", "1 050,60", "4,20"))

# Titre suédois acheté en euros à Francfort (le cours de l'avis est en €).
SIVERS_FRANKFURT = ops_avis(
    value(*SIVERS)
    + operation("11-05-2026", "00F0000000040101", "15:31:41", "Achat", "3 000", "0,2255",
                "676,50", "2,37", "678,87", venue="FRANCFORT",
                execution="Exécution fractionnée"),
)  # fmt: skip

# Avis en dollars : la ligne de taux est une hypothèse (pas d'avis réel en devise sous la main).
APPLE_USD = ops_avis(
    value(*APPLE)
    + operation("04-12-2026", "00F0000000050101", "16:30:00", "Achat", "10", "100,00",
                "925,93", "2,00", "927,93", venue="NASDAQ", currency="USD",
                fx_line="Taux de change 1,0800\n"),
    kind="CTO",
)  # fmt: skip

# Brut faux (6 x 175,10 = 1 050,60) : à vérifier.
INCOHERENT = ops_avis(
    value(*EL)
    + operation("21-11-2026", "00F0000000060101", "10:00:00", "Achat", "6", "175,10",
                "1 060,60", "3,68", "1 064,28"),
)  # fmt: skip

# Montant net absent : illisible.
TRUNCATED = ops_avis(
    value(*EL)
    + operation("22-11-2026", "00F0000000070101", "10:00:00", "Achat", "1", "170,00",
                "170,00", "1,00", None),
)  # fmt: skip

UNKNOWN = "RELEVÉ DE COMPTE\nM CLIENT EXEMPLE\nSolde au 30 novembre 2026 1 234,56 €\n"
