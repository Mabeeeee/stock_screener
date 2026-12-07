# Référentiel des valeurs et recherche

Comment l'application connaît les actions (nom, ISIN, ticker, place, devise) et comment on
les retrouve depuis une barre de recherche ou à partir de l'ISIN d'un avis Fortuneo.

| Quoi | Où |
|---|---|
| Téléchargement et lecture de la liste Euronext | `backend/stock_screener/referential/euronext.py` |
| Places de cotation (MIC, suffixes Yahoo) | `backend/stock_screener/referential/markets.py` |
| Normalisation du texte, contrôle des ISIN | `backend/stock_screener/referential/normalize.py` |
| Recherche en ligne (Yahoo) | `backend/stock_screener/referential/online.py` |
| Mise à jour, recherche, ajout | `backend/stock_screener/referential/service.py` |
| Recherche côté écran (saisie manuelle, barre latérale de l'Analyse) | `frontend/src/lib/search.svelte.ts` |
| Mise à jour automatique au lancement | `backend/stock_screener/referential/background.py` |
| Routes HTTP | `backend/stock_screener/api/instruments.py` |

Les valeurs sont stockées dans les tables `instrument` et `listing`, décrites dans
[base-de-donnees.md](base-de-donnees.md).

---

## 1. Deux sources, une base

```mermaid
flowchart LR
    subgraph Hors ligne
        EN["Liste Euronext<br/>(CSV public, ~1 800 cotations)"]
    end
    subgraph En ligne, à la demande
        YH["Recherche Yahoo<br/>(via yfinance)"]
    end
    EN -->|"au lancement si > 30 jours<br/>ou bouton « Mettre à jour »"| DB[(instrument<br/>+ listing)]
    YH -->|"valeur choisie par l'utilisateur"| DB
    DB -->|"recherche instantanée<br/>(nom, ticker, ISIN)"| UI["Barre de recherche"]
    UI -.->|"pas trouvé ?"| YH
```

| | Liste Euronext | Recherche Yahoo |
|---|---|---|
| Couvre | Paris, Amsterdam, Bruxelles, Lisbonne, Dublin, Milan, Oslo (marchés principaux, Growth, Access) | Le reste du monde : NASDAQ, NYSE, Stockholm, Francfort… |
| Quand | Téléchargée au lancement si elle a plus de 30 jours | Uniquement quand l'utilisateur la lance |
| ISIN | Toujours, et fiable | Seulement si la recherche **portait sur** un ISIN |
| Vitesse | Recherche en ~2 ms | ~1 s par recherche |
| Hors ligne | Oui (une fois téléchargée) | Non |

### Pourquoi pas OpenFIGI (prévu au départ)

Testé sur tes valeurs : OpenFIGI renvoie des codes de place Bloomberg (`GF`, `GY`, `NA`…)
qu'il faudrait convertir en tickers Yahoo, alors que la **recherche Yahoo par ISIN renvoie
directement le bon ticker** (`NL0009805522` → `NBIS`, `SE0003917798` → `SIVE.ST`).

### Le piège des ISIN Yahoo

Dans l'autre sens, l'ISIN que Yahoo annonce pour un ticker est **souvent faux** (testé :
faux pour `NBIS` et pour `EL.PA`). D'où la règle :

> Une valeur ajoutée depuis une recherche **par nom** n'a pas d'ISIN (`instrument.isin` NULL).
> Il sera complété plus tard par la liste Euronext ou par un avis Fortuneo.

---

## 2. La liste Euronext

**Source :** l'export CSV de [live.euronext.com](https://live.euronext.com/fr/markets/equities),
public, sans clé d'API, mis à jour chaque séance (≈ 450 Ko). On n'en garde que : nom, ISIN,
symbole, marché, devise. Les cours du fichier sont ignorés : ils viendront du `PriceProvider`.

**Lignes écartées :**
- les cotations secondaires : « Euronext Global Equity Market », « Trading After Hours »,
  « EuroTLX », « Euronext Expert Market » (la même action apparaît 3 ou 4 fois sinon) ;
- les ISIN invalides (clé de contrôle vérifiée).

**Une ligne peut couvrir plusieurs places** (« Euronext Paris, Amsterdam ») : elle donne une
cotation par place.

**Du symbole Euronext au ticker Yahoo :** symbole + suffixe de la place.

| Marché Euronext | MIC | Suffixe | Exemple |
|---|---|---|---|
| Euronext Paris / Growth Paris / Access Paris | XPAR / ALXP / XMLI | `.PA` | `EL.PA`, `AL2SI.PA` |
| Euronext Amsterdam | XAMS | `.AS` | `ASML.AS` |
| Euronext Brussels (+ Growth, Access) | XBRU / ALXB / MLXB | `.BR` | `IMMO.BR` |
| Euronext Lisbon (+ Growth, Access) | XLIS / ALXL / ENXL | `.LS` | `RENE.LS` |
| Euronext Dublin (+ Growth) | XMSM / XESM | `.IR` | `KMR.IR` |
| Euronext Milan (+ Growth) | MTAA / EXGM | `.MI` | `EM.MI` |
| Oslo Børs, Expand, Growth Oslo | XOSL / XOAS / MERK | `.OL` | `DFENS.OL` |

Règle vérifiée sur un échantillon de chaque place : tous les tickers existent sur Yahoo,
sauf quelques lignes très peu liquides d'Euronext Access Paris (bons de souscription, valeurs
radiées). Celles-ci restent cherchables ; elles n'auront simplement pas de cours.

> Les lignes à `NaN` renvoyées par yfinance (séance non clôturée, jour férié d'une place)
> sont écartées par le `PriceProvider` : voir [cours.md](cours.md).

### Mise à jour

```mermaid
flowchart TD
    A[Lignes du CSV, regroupées par ISIN] --> B{ISIN déjà connu ?}
    B -- oui --> U[Mettre à jour nom / pays si changés]
    B -- non --> C{Un de ses tickers existe déjà<br/>sur une valeur sans ISIN ?<br/><i>ajoutée depuis Yahoo</i>}
    C -- oui --> M[Lui donner l'ISIN : même valeur]
    C -- non --> N[Créer la valeur]
    U & M & N --> L[Pour chaque place : créer ou mettre à jour la cotation<br/>ticker, devise, libellé du marché]
    L --> T{Ticker déjà pris par<br/>une AUTRE valeur ?}
    T -- oui --> X[/Conflit signalé, cotation ignorée/]
    T -- non --> P{La valeur a déjà une<br/>cotation de référence ?}
    P -- oui --> K[On la garde]
    P -- non --> R["Choisir : place du pays de l'ISIN d'abord,<br/>puis marché principal > Growth > Access"]
```

- **Rien n'est jamais supprimé** : une valeur radiée reste en base, car des transactions
  peuvent y faire référence.
- La date de mise à jour est notée dans `app_meta` (`referential.euronext.refreshed_at`).
- Sur la vraie liste : environ 1 800 cotations pour 1 790 valeurs, en 0,35 s au premier
  import et 0,06 s ensuite.
- **Échec** (hors ligne, format changé) : journalisé, l'app continue avec le référentiel
  existant. Un changement de format est détecté par l'en-tête et lève `EuronextFormatError`.

**Cotation de référence.** C'est celle qui fournira les cours. ASML a un ISIN néerlandais et
est cotée à Paris et à Amsterdam : Amsterdam est choisie. Un choix existant n'est jamais
écrasé par une mise à jour.

---

## 3. Recherche locale

`GET /api/instruments/search?q=…` : instantanée, insensible aux accents, à la casse et à la
ponctuation.

**Normalisation** (`normalize`), appliquée au nom stocké (`instrument.search_name`) comme à
la saisie :

| Saisie ou nom | Normalisé |
|---|---|
| `L'Oréal` | `l oreal` |
| `Société  GÉNÉRALE` | `societe generale` |
| `AIR FRANCE -KLM` | `air france klm` |

**Ce qui est trouvé :**
- par **mots, dans n'importe quel ordre** : `générale soc` → Société Générale ;
- par **nom collé** : `loreal` → L'Oréal (les espaces sont aussi ignorés) ;
- par **ticker** (début) : `gle` → GLE.PA ;
- par **ISIN** exact.

**Ordre des résultats :**

| Priorité | Critère | Exemple (`EL`) |
|---|---|---|
| 1 | ISIN exact | |
| 2 | Ticker exact (avec ou sans suffixe) | **EssilorLuxottica** (EL.PA) |
| 3 | Le nom commence par la saisie | **Elis** |
| 4 | Chaque mot saisi commence un mot du nom | |
| 5 | Le ticker commence par la saisie | Elica (ELC.MI) |
| 6 | Le reste (contient) | |

À égalité : marché principal avant Growth puis Access, puis nom le plus court.

Les caractères `%` et `_` sont neutralisés : ce sont des jokers en SQL.

---

## 4. Recherche en ligne et ajout

```mermaid
sequenceDiagram
    actor U as Utilisateur
    participant UI as Interface
    participant API as API locale
    participant Y as Yahoo
    participant DB as SQLite

    U->>UI: tape « nebius »
    UI->>API: GET /instruments/search?q=nebius
    API->>DB: recherche locale
    DB-->>UI: aucun résultat
    U->>UI: « Chercher en ligne »
    UI->>API: GET /instruments/search/online?q=nebius
    API->>Y: recherche
    Y-->>UI: NBIS (NASDAQ), YDX.F (Francfort)…
    U->>UI: choisit NBIS
    UI->>API: POST /instruments/from-online
    API->>Y: devise de NBIS
    API->>DB: crée la valeur (sans ISIN) + la cotation
    API-->>UI: Nebius Group, NBIS, NASDAQ, USD
```

**Règles d'ajout (`add_from_online`) :**
- **Idempotent** : si le ticker existe déjà, on renvoie la valeur existante.
- **ISIN** seulement s'il a servi à la recherche. Dans ce cas, s'il correspond à une valeur
  déjà connue, la nouvelle cotation lui est **rattachée** au lieu de créer un doublon : ASML
  au NASDAQ rejoint ASML Amsterdam et ASML Paris.
- La **devise** est demandée à Yahoo au moment de l'ajout. Si elle est introuvable, rien
  n'est enregistré (erreur 502). Elle est gardée telle quelle : `GBp` (pence) ≠ `GBP`.
- **Place** : le code Yahoo est converti en MIC (`NMS` → `XNAS`, `STO` → `XSTO`, `FRA` →
  `XFRA`…). Une place inconnue est enregistrée comme `YH:<code>`.
- La cotation devient la cotation de référence si la valeur n'en avait pas.

**Cas des avis Fortuneo** (prochaine étape) : l'import cherchera l'ISIN dans le référentiel
local, puis en ligne **par ISIN** (donc avec un ISIN fiable). Testé sur tes avis :

| ISIN de l'avis | Trouvé | Place | Devise |
|---|---|---|---|
| `FR0000121667` | EL.PA (local) | Euronext Paris | EUR |
| `NL0010273215` | ASML.AS (local) | Euronext Amsterdam | EUR |
| `NL0009805522` | NBIS (en ligne) | NASDAQ | USD |
| `SE0003917798` | SIVE.ST (en ligne) | Nasdaq Stockholm | SEK |

Tu as vendu Sivers à **Francfort**, mais Yahoo propose sa cotation principale, Stockholm.
C'est la bonne pour les cours (plus liquide) : la place d'exécution reste notée sur chaque
transaction, et le PRU est en € quoi qu'il arrive.

---

## 5. Routes HTTP

| Méthode | Route | Rôle |
|---|---|---|
| `GET` | `/api/instruments/search?q=&limit=20` | Recherche locale (≤ 50 résultats) |
| `GET` | `/api/instruments/{id}` | Une valeur et sa cotation de référence (fiche de l'Analyse) |
| `GET` | `/api/instruments/search/online?q=` | Recherche Yahoo, avec pour chaque résultat l'`instrument_id` s'il est déjà connu |
| `POST` | `/api/instruments/from-online` | Ajoute un résultat en ligne (corps : le `candidate` reçu, plus `isin` éventuel) |
| `GET` | `/api/referential` | Date de mise à jour, nombre de valeurs et de cotations |
| `POST` | `/api/referential/refresh` | Force le téléchargement de la liste Euronext |

Codes d'erreur : **502** si Yahoo ou Euronext ne répond pas, **422** si l'ISIN fourni est
invalide, **503** si la base n'est pas ouverte.

Les sources externes sont injectées dans `create_app(online_search=…, fetch_euronext=…)` :
les tests utilisent une fausse recherche et un CSV synthétique, **sans réseau**.

---

## 6. Limites connues

- **ETF** : l'export Euronext des ETF ne fonctionne pas (erreur 500 côté Euronext). Les ETF
  se trouvent par la recherche en ligne.
- **Valeurs détenues en premier** dans les résultats : à faire quand les positions seront
  branchées sur l'API.
- Yahoo n'est pas une API officielle : la recherche en ligne peut casser. Elle est derrière
  l'interface `OnlineSearch`, remplaçable sans toucher au reste.
