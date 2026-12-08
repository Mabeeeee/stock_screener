"""Réponses des sources d'annonces, au format réel (raccourcies) : tests sans réseau.

Apostrophes typographiques et lignes longues : ce sont celles des documents réels.
"""

# ruff: noqa: RUF001, E501

import json


def infofi_record(
    when, subtype, title, language, file, type_label="Informations réglementées continues"
):
    return {
        "informationdeposee_inf_dat_emt": when,
        "fichierdecontenu_inf_fic_nom": file,
        "type_d_information": type_label,
        "sous_type_d_information": subtype,
        "informationdeposee_inf_tit_inf": title,
        "informationdeposee_inf_lng_inf": language,
        "url_de_recuperation": f"https://fr.ftp.opendatasoft.com/datadila/INFOFI/{file}",
    }


INFOFI = {
    "total_count": 6,
    "results": [
        infofi_record(
            "2026-12-04T16:45:00+00:00",
            "Total du nombre de droits de vote et du capital",
            "Soitec - Information relative au nombre total de droits de vote",
            "Français",
            "MKW/2026/12/FR1.pdf",
        ),
        infofi_record(
            "2026-12-04T16:45:00+00:00",
            "Total du nombre de droits de vote et du capital",
            "Soitec - Information regarding the total number of voting rights",
            "Anglais",
            "MKW/2026/12/EN1.pdf",
        ),
        infofi_record(
            "2026-11-18T16:45:00+00:00",
            "Informations privilégiées",
            "Soitec publie le chiffre d’affaires du deuxième trimestre et les résultats semestriels",
            "Français",
            "MKW/2026/11/FR2.pdf",
        ),
        infofi_record(
            "2026-11-18T16:45:00+00:00",
            "Informations privilégiées",
            "Soitec Reports Second Quarter Revenue And Half-Year Results",
            "Anglais",
            "MKW/2026/11/EN2.pdf",
        ),
        infofi_record(
            "2026-09-17T05:30:00+00:00",
            "Informations privilégiées",
            "Soitec lance une émission d’obligations à option de remboursement",
            "Français",
            "MKW/2026/09/FR3.pdf",
        ),
        infofi_record(
            "2026-10-16T13:47:00+00:00",
            "Décision de franchissement de seuil",
            "Franchissement de seuil",
            "Français",
            "307/2026/10/FR4.pdf",
        ),
    ],
}


def infofi_body() -> bytes:
    return json.dumps(INFOFI).encode()


GOOGLE_RSS = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>Google Actualit\xc3\xa9s</title>
<item><title>Soitec : la photonique prend le relais - Le Revenu</title>
 <link>https://news.google.com/rss/articles/A1</link><guid isPermaLink="false">A1</guid>
 <pubDate>Thu, 26 Nov 2026 08:00:00 GMT</pubDate><source url="https://www.lerevenu.com">Le Revenu</source></item>
<item><title>L'action Soitec d\xc3\xa9visse de 4,5 % - Id\xc3\xa9al Investisseur</title>
 <link>https://news.google.com/rss/articles/A2</link><guid isPermaLink="false">A2</guid>
 <pubDate>Fri, 27 Nov 2026 08:00:00 GMT</pubDate><source url="https://www.ideal-investisseur.fr">Id\xc3\xa9al Investisseur</source></item>
<item><title>SOITEC Cours Action SOI, Cotation Bourse Euronext Paris - Boursorama</title>
 <link>https://news.google.com/rss/articles/A3</link><guid isPermaLink="false">A3</guid>
 <pubDate>Sun, 06 Dec 2026 08:12:00 GMT</pubDate><source url="https://www.boursorama.com">Boursorama</source></item>
<item><title>Les semi-conducteurs europ\xc3\xa9ens rebondissent - Les Echos</title>
 <link>https://news.google.com/rss/articles/A4</link><guid isPermaLink="false">A4</guid>
 <pubDate>Mon, 07 Dec 2026 08:00:00 GMT</pubDate><source url="https://www.lesechos.fr">Les Echos</source></item>
<item><title>Soitec s'envole en Bourse - Les Echos</title>
 <link>https://news.google.com/rss/articles/A5</link><guid isPermaLink="false">A5</guid>
 <pubDate>Tue, 01 Dec 2026 08:00:00 GMT</pubDate><source url="https://www.lesechos.fr">Les Echos</source></item>
<item><title>Soitec s'envole en Bourse - Investir Les Echos</title>
 <link>https://news.google.com/rss/articles/A6</link><guid isPermaLink="false">A6</guid>
 <pubDate>Tue, 01 Dec 2026 09:00:00 GMT</pubDate><source url="https://investir.lesechos.fr">Investir Les Echos</source></item>
<item><title>Vieil article Soitec - Les Echos</title>
 <link>https://news.google.com/rss/articles/A7</link><guid isPermaLink="false">A7</guid>
 <pubDate>Mon, 01 Jan 2024 08:00:00 GMT</pubDate><source url="https://www.lesechos.fr">Les Echos</source></item>
</channel></rss>"""

YAHOO_NEWS = [
    {
        "id": "y1",
        "content": {
            "title": "Soitec Stock Looks Above Fair Value",
            "pubDate": "2026-12-04T09:16:02Z",
            "provider": {"displayName": "Simply Wall St."},
            "canonicalUrl": {"url": "https://finance.yahoo.com/y1"},
        },
    },
    {
        "id": "y2",
        "content": {
            "title": "Soitec shares jump on AI photonics demand",
            "pubDate": "2026-12-03T17:49:34Z",
            "provider": {"displayName": "Reuters"},
            "clickThroughUrl": {"url": "https://www.reuters.com/y2"},
        },
    },
]


def bdif_company(jeton="RS00003402", name="SOITEC", role="SocieteConcernee"):
    return {"jeton": jeton, "raisonSociale": name, "role": role}


BDIF = {
    "total": 3,
    "result": [
        {
            "numero": "2026DD1153051",
            "datePublication": "2026-11-30T18:06:07.5289077+01:00",
            "documents": [{"path": "2026/2026DD1153051/AAA.pdf", "accessible": True}],
            "societes": [bdif_company()],
        },
        {
            "numero": "2026DD1146333",
            "datePublication": "2026-10-26T18:00:00+01:00",
            "documents": [{"path": "2026/2026DD1146333/BBB.pdf", "accessible": True}],
            "societes": [bdif_company()],
        },
        {
            "numero": "2025DD0000001",
            "datePublication": "2025-01-10T18:00:00+01:00",
            "documents": [{"path": "2025/2025DD0000001/CCC.pdf", "accessible": True}],
            "societes": [bdif_company(), bdif_company("RS999", "SOITEC PARTNERS", "Declarant")],
        },
    ],
}

# Texte extrait d'une déclaration réelle (3 achats sur le marché)
DD_PURCHASES = """2026DD1153051 27 novembre 2026
FR0013227113 - DD194994
Déclaration individuelle relative aux opérations des personnes
NOM /FONCTION DE LA PERSONNE EXERCANT DES RESPONSABILITES DIRIGEANTES OU DE LA
PERSONNE ETROITEMENT LIEE :
Fonds Stratégique de Participations SAS, ADMINISTRATEUR
NOTIFICATION INITIALE / MODIFICATION:
Notification initiale
COORDONNEES DE L’EMETTEUR
NOM : SOITEC
DETAIL DE LA TRANSACTION 1
DATE DE LA TRANSACTION : 24 novembre 2026
LIEU DE LA TRANSACTION : Euronext Paris
NATURE DE LA TRANSACTION : Acquisition
DESCRIPTION DE L’INSTRUMENT FINANCIER : Action
INFORMATION DETAILLEE PAR OPERATION
PRIX UNITAIRE : 94.4926 Euro
VOLUME : 132 815.0000
INFORMATIONS AGREGEES
PRIX : 94.4926 Euro
VOLUME : 132 815.0000
TRANSACTION LIEE A L’EXERCICE DE PROGRAMMES D’OPTIONS SUR ACTIONS OU SUR UNE ATTRIBUTION
D’ACTIONS GRATUITES OU DE PERFORMANCES : NON
DETAIL DE LA TRANSACTION 2
DATE DE LA TRANSACTION : 25 novembre 2026
NATURE DE LA TRANSACTION : Acquisition
DESCRIPTION DE L’INSTRUMENT FINANCIER : Action
INFORMATIONS AGREGEES
PRIX : 87.4856 Euro
VOLUME : 100 859.0000
TRANSACTION LIEE A L’EXERCICE DE PROGRAMMES D’OPTIONS SUR ACTIONS OU SUR UNE ATTRIBUTION
D’ACTIONS GRATUITES OU DE PERFORMANCES : NON
DATE DE RECEPTION DE LA NOTIFICATION : 27 novembre 2026
"""

# Attribution d'actions de performance (prix nul, liée à un plan) : pas un achat
DD_PERFORMANCE_SHARES = """NOM /FONCTION DE LA PERSONNE EXERCANT DES RESPONSABILITES DIRIGEANTES OU DE LA
PERSONNE ETROITEMENT LIEE :
Prénom NOM, Membre du Conseil d'administration
NOTIFICATION INITIALE / MODIFICATION:
DETAIL DE LA TRANSACTION
DATE DE LA TRANSACTION : 26 octobre 2026
NATURE DE LA TRANSACTION : Acquisition d’actions de performance
DESCRIPTION DE L’INSTRUMENT FINANCIER : Action
INFORMATIONS AGREGEES
PRIX : 0.0000 Euro
VOLUME : 345.0000
TRANSACTION LIEE A L’EXERCICE DE PROGRAMMES D’OPTIONS SUR ACTIONS OU SUR UNE ATTRIBUTION
D’ACTIONS GRATUITES OU DE PERFORMANCES : OUI
"""

DD_SALE = """PERSONNE ETROITEMENT LIEE :
Jean Exemple, Directeur général
NOTIFICATION INITIALE / MODIFICATION:
DETAIL DE LA TRANSACTION
DATE DE LA TRANSACTION : 3 mars 2026
NATURE DE LA TRANSACTION : Cession
DESCRIPTION DE L’INSTRUMENT FINANCIER : Action
INFORMATIONS AGREGEES
PRIX : 1 250,50 Euro
VOLUME : 1 000
"""
