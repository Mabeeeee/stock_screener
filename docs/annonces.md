# Annonces d'une valeur

Sous la santé financière, l'écran **Recherche avancée** (`#/recherche/<id>`, voir
[recherche.md](recherche.md)) liste les annonces des **6 derniers mois** : résultats et
communiqués officiels de la société, articles de la presse financière, vie du titre (droits
de vote, franchissements de seuil, rachats d'actions) et **déclarations des dirigeants**
(leurs achats et ventes de titres).

Ces annonces (titres) et le texte des publications de résultats servent de matière à
l'analyse par un modèle de langage : voir [ia.md](ia.md).

| Quoi | Où |
|---|---|
| Carte « Annonces » | `frontend/src/lib/components/AnnouncementsCard.svelte` (dans `routes/Research.svelte`) |
| Filtres, mois, lignes des dirigeants (fonctions pures) | `frontend/src/lib/announcements.ts` (+ `announcements.test.ts`) |
| Routes HTTP | `backend/stock_screener/api/research.py` |
| Cache, rafraîchissement, réponse | `backend/stock_screener/research/announcements.py` |
| Classement, doublons, presse, déclarations (Python pur) | `backend/stock_screener/domain/announcements.py` |
| Interfaces des sources | `backend/stock_screener/providers/news.py` |
| Informations réglementées | `backend/stock_screener/providers/info_financiere.py` |
| Presse (Google Actualités, Yahoo) | `backend/stock_screener/providers/press.py` |
| Déclarations des dirigeants (AMF) | `backend/stock_screener/providers/amf_bdif.py` |
| Tables | `announcement`, `insider_trade`, `announcement_fetch`, `announcement_settings` (migration `0008`, voir [base-de-donnees.md](base-de-donnees.md)) |
| Tests | `tests/test_announcements.py`, données au format réel dans `tests/news_samples.py` |

---

## 1. Mise en page

```text
┌ Annonces  6 derniers mois ───────────────────────────────────────── [Actualiser] ┐
│ [Tout (94)|Résultats (5)|Communiqués (9)|Presse (47)|Vie du titre (31)|Dirigeants (2)] │
│                                                                                │
│ Décembre 2026                                                                  │
│ 4 déc.   Vie du titre  Soitec - Information relative au nombre total de droits…│
│ 17:45                  Total du nombre de droits de vote et du capital · EN    │
│ 2 déc.   Presse        Séance à l'équilibre pour Soitec                        │
│ 08:12                  Boursier.com                                            │
│ Novembre 2026                                                                  │
│ 30 nov.  Dirigeants    Achat · 296 356 actions · 27,0 M€ (cours moyen 91,16 €) │  (en vert)
│ 18:06                  Fonds Stratégique de Participations SAS, ADMINISTRATEUR · déclaration │
│ 18 nov.  Résultats     Soitec publie le chiffre d'affaires du deuxième trimestre…│
│ 17:45                  Informations privilégiées · EN                          │
│ …                                                                              │
│ Presse : médias pour investisseurs, titres contenant « SOITEC » Modifier       │
│ Sources : info-financiere.gouv.fr (lu le …) · Google Actualités (…) · Yahoo (…) │
│ · AMF (…). Société à l'AMF : SOITEC.                                           │
└────────────────────────────────────────────────────────────────────────────────┘
```

- **Filtres** : Tout, Résultats, Communiqués, Presse, Vie du titre, Dirigeants, avec le
  nombre d'annonces de chacun. « Tout » contient toutes les catégories.
- **10 annonces par page** (`paginate`, `PAGE_SIZE`), du plus récent au plus ancien :
  « ‹ Plus récentes · Page 2 / 7 · Plus anciennes › » sous la liste. Changer de filtre ou de
  valeur ramène à la page 1.
- **Regroupement par mois** (dans la page affichée) ; date et heure **de Paris**.
- **Liens** : le titre ouvre le document (PDF officiel, article) dans le navigateur du
  système (pywebview ouvre les liens `target="_blank"` à l'extérieur) ; **EN** ouvre la
  version anglaise d'un dépôt.
- **Dirigeants** : nature (Achat en vert, Vente en orange, sinon le libellé déclaré),
  nombre de titres, montant et cours moyen quand il y a un prix ; puis le déclarant (nom et
  fonction, tels que publiés par l'AMF) et le lien vers la déclaration.
- **Requête presse** : « Modifier » change le nom cherché dans les titres (homonymes,
  nom usuel différent du nom officiel) ; « Revenir à … » rétablit le nom par défaut.
- **Sources** : dernière lecture de chacune ; une source en échec est en orange (cache
  affiché) ; une source non interrogée dit pourquoi (pas d'ISIN, société introuvable à l'AMF).

---

## 2. Les sources

| Source | Quoi | Comment |
|---|---|---|
| **info-financiere.gouv.fr** | Informations réglementées : communiqués, rapports financiers, droits de vote, seuils, rachats d'actions | API Opendatasoft, jeu `flux-amf-new-prod`, filtre par **ISIN** et date de dépôt |
| **Google Actualités** | Presse française (et étrangère) | Flux RSS `news.google.com/rss/search?q="<nom>" when:183d&hl=fr&gl=FR` |
| **Yahoo** | Presse, surtout anglo-saxonne | `yfinance.Ticker(<ticker>).news` |
| **AMF, base BDIF** | Déclarations des dirigeants | API JSON du site `bdif.amf-france.org` (type `DD`), puis lecture du PDF de chaque déclaration |

### Gratuité et conditions

**Aucune source n'est payante ni ne demande de clé ou de compte.** Ce qu'il faut savoir :

| Source | Statut | Point d'attention |
|---|---|---|
| info-financiere.gouv.fr | Service public (DILA), données ouvertes, API publique | Quotas de l'API pour les appels anonymes, très au-dessus de notre usage |
| AMF (BDIF) | Données publiques de l'AMF | **API non documentée** (celle du site) : elle peut changer sans prévenir |
| Google Actualités (RSS) | Flux public, gratuit | Pas d'API officielle ; Google limite les requêtes trop rapprochées (**erreur 429** constatée pendant les tests) : on interroge au plus une fois par heure et par valeur |
| Yahoo (yfinance) | Non officiel, comme pour les cours | Peut casser ; usage personnel |

Pour un usage personnel, tout est en règle. Pour une diffusion plus large (webapp), il
faudra revoir Google et Yahoo (conditions d'utilisation pensées pour un usage personnel).

### Couverture

- **Informations réglementées** : sociétés dont la France est l'**État membre d'origine**,
  y compris certaines étrangères (STMicroelectronics). **Pas** Stellantis ni Airbus
  (déposées aux Pays-Bas), ni les valeurs américaines : pour elles, seulement la presse.
- **AMF** : sociétés françaises cotées. La société est retrouvée **par son nom** (l'API n'a
  pas de recherche par ISIN) : on garde la société concernée la plus fréquente dont le
  nom commence comme celui de la valeur. Son identifiant (« jeton », ex. `RS00003402`) est
  gardé en base. Introuvable : nouvel essai 30 jours plus tard.

---

## 3. Classement

Fait par `domain/announcements.py` à partir du sous-type officiel et du titre :

| Catégorie | Contenu |
|---|---|
| **Résultats** (`RESULTS`) | Sous-types « Rapports financiers et d'audit annuels / semestriels », « Information financière trimestrielle » ; ou communiqué dont le titre parle de résultats, chiffre d'affaires, revenue, trimestre, semestre, EBITDA… (sauf assemblée générale, mise à disposition de documents) |
| **Communiqués** (`RELEASE`) | Les autres informations réglementées : émissions obligataires, acquisitions, dividendes, gouvernance… |
| **Presse** (`PRESS`) | Google Actualités et Yahoo, filtrés (voir plus bas) |
| **Vie du titre** (`SECURITY`) | Droits de vote et capital, franchissements de seuil, rachats d'actions et actions propres, contrat de liquidité ; aussi d'après le titre (« actions propres », « share buyback »…) |
| **Dirigeants** (`INSIDER`) | Déclarations AMF |

Les mots-clés sont des expressions régulières en tête de `domain/announcements.py`, sur le
texte normalisé (minuscules, sans accents).

### Doublons français / anglais

La plupart des sociétés déposent chaque communiqué en français et en anglais. Deux dépôts
au **même instant (à la minute) et de même sous-type** sont regroupés : on garde le
français, avec le lien **EN** vers l'anglais. Un dépôt dans une seule langue est gardé.

### Presse : médias pour investisseurs

Un article est gardé si :
1. son média est dans la liste `INVESTOR_MEDIA` : Les Echos, Investir, Boursier.com,
   BFM Bourse, Zonebourse, MarketScreener, Boursorama, ABC Bourse, Le Revenu, L'Agefi,
   Cercle Finance, Option Finance / AOF, Capital, Investing.com, La Tribune, Challenges,
   Mieux Vivre Votre Argent, Reuters, Bloomberg, Financial Times, WSJ, Barron's,
   MarketWatch, Morningstar, CNBC… Les sites d'articles à la chaîne (ex. Idéal
   Investisseur : la moitié des résultats Google pour Soitec) et la presse généraliste
   sont écartés ;
2. le **nom recherché** est dans le titre (mots entiers, sans accents ni casse) : écarte
   les articles de marché qui ne parlent pas de la valeur et la plupart des homonymes ;
3. ce n'est pas une page de cours ou de forum (« Cours Action… Cotation Bourse ») ;
4. son titre n'a pas déjà été vu (même article repris par deux médias du même groupe : le
   plus ancien est gardé).

**Nom recherché par défaut** (`press_name`) : le nom de la valeur, sans forme juridique ni
abréviation finale : `VEOLIA ENVIRON.` → `VEOLIA`, `Nebius Group N.V.` → `Nebius`,
`BNP PARIBAS ACT.A` → `BNP PARIBAS`. Modifiable par valeur (table `announcement_settings`).

Pour ajouter ou retirer un média : la liste `INVESTOR_MEDIA` (début du nom du média,
normalisé).

---

## 4. Déclarations des dirigeants

Chaque déclaration AMF est un PDF au format fixe (article L.621-18-2 du Code monétaire et
financier). `parse_declaration` en lit :

| Champ du PDF | Donnée |
|---|---|
| « … PERSONNE ETROITEMENT LIEE : » | Déclarant : nom et fonction |
| « NATURE DE LA TRANSACTION » | Acquisition, Cession, Souscription, Acquisition d'actions de performance… |
| « DATE DE LA TRANSACTION » | Date (« 24 novembre 2026 ») |
| « INFORMATIONS AGREGEES » : PRIX, VOLUME | Prix (devise) et nombre de titres de la transaction |
| « DESCRIPTION DE L'INSTRUMENT FINANCIER » | Action, option… |
| « … ACTIONS GRATUITES OU DE PERFORMANCES : OUI/NON » | Liée à un plan (`plan`) |

Une déclaration peut contenir plusieurs transactions (plusieurs jours d'achats) : elles
sont résumées en une ligne (`summarize`).

**Achat ou pas ?** Une « acquisition » n'est un **achat** que si son prix est positif et
qu'elle n'est pas liée à un plan : l'attribution gratuite d'actions de performance (prix
0, plan = OUI, fréquente chez LVMH) n'est pas un signal d'achat. Elle s'affiche avec son
libellé (« Acquisition d'actions de performance · 345 actions »), sans couleur. Toute
cession est une **vente**. Achats et ventes dans la même déclaration : « Achats et ventes ».

**Lecture par lots** : la liste des déclarations vient de l'API, le détail de chaque PDF
(un téléchargement chacun). Au plus 12 PDF sont lus par actualisation
(`DOCUMENTS_PER_REFRESH`), les plus récents d'abord ; les autres s'affichent « Détail lu à
la prochaine actualisation ». Un PDF illisible reste en attente et sera relu.

---

## 5. Cache et rafraîchissement

| Règle | Valeur |
|---|---|
| Fenêtre affichée | 6 mois (`WINDOW_DAYS` = 183) |
| Relecture d'une source | à l'ouverture si sa dernière lecture a plus d'**une heure** (`MAX_AGE`), ou « Actualiser » |
| Après un échec | cache gardé, erreur affichée, nouvel essai après **15 min** (`RETRY_AFTER`) |
| Informations réglementées, presse | une lecture réussie **remplace** les annonces de la source |
| Déclarations AMF | ajoutées (jamais relues une fois le PDF lu) |
| Suppression | annonces de plus de 400 jours (`KEEP_DAYS`) |

Les sources sont lues l'une après l'autre pendant la requête : la première ouverture d'une
valeur prend 2 à 6 secondes (dont la lecture des PDF de l'AMF). La santé financière
s'affiche sans attendre (requête séparée).

Changer le nom recherché relit la presse (Google et Yahoo) tout de suite, sans toucher
aux autres sources.

---

## 6. API

| Méthode | Route | Rôle |
|---|---|---|
| `GET` | `/api/research/instruments/{id}/announcements` | Annonces des 6 derniers mois ; relit les sources de plus d'une heure. 404 si la valeur est inconnue |
| `POST` | `/api/research/instruments/{id}/announcements/refresh` | Relit toutes les sources tout de suite. Même réponse |
| `PUT` | `/api/research/instruments/{id}/press-name` | Corps `{name}` (vide ou `null` : nom par défaut ; 80 caractères au plus, sinon 422). Relit la presse. Même réponse |

Réponse :

| Champ | Contenu |
|---|---|
| `instrument_id`, `name` | Identité |
| `window_days` | 183 |
| `counts` | `{ALL, RESULTS, RELEASE, PRESS, SECURITY, INSIDER}` |
| `items` | Du plus récent au plus ancien : `id`, `category`, `published_at` (UTC), `title`, `subtype` (sous-type officiel), `publisher` (média), `url`, `alt_url` (version anglaise), `language`, `source` (`INFO_FINANCIERE`, `GOOGLE_NEWS`, `YAHOO`, `AMF`), `pending`, `insider` |
| `items[].insider` | Déclarations lues : `person`, `kind` (`buy`, `sell`, `mixed`, `other`), `natures`, `volume`, `amount`, `average_price`, `currency`, `first_date`, `last_date`, `instrument` ; sinon `null` |
| `sources` | Par source : `key`, `label`, `active`, `fetched_at`, `error`, `note` |
| `press_name`, `press_name_default` | Nom recherché dans la presse, et celui par défaut |
| `amf_issuer` | Société retrouvée à l'AMF, sinon `null` |

---

## 7. Tests

`tests/test_announcements.py`, sans réseau, avec des réponses au format réel
(`tests/news_samples.py`) :
- lecture de chaque source (paramètres envoyés, dates, titres sans le média, échecs) ;
- classement, regroupement français / anglais, filtre de la presse, nom par défaut ;
- déclarations : achats sur plusieurs jours, actions de performance, vente avec nombres à
  la française, achats et ventes mélangés ;
- cache : relecture après une heure, échec qui garde le cache et attend 15 min, PDF
  illisible gardé en attente, lecture par lots, société AMF introuvable, valeur sans ISIN
  ni ticker, changement du nom recherché, purge ;
- routes ; et un test `network` (`make test-network`) sur les vraies sources (TotalEnergies).

`frontend/src/lib/announcements.test.ts` : libellés des filtres, regroupement par mois à
l'heure de Paris, lignes des déclarations.
