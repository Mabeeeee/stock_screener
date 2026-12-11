# Base de données SQLite

Comment l'application stocke ses données, fait évoluer son schéma et calcule les PRU.
Les schémas sont en [Mermaid](https://mermaid.js.org/) : ils s'affichent sur GitHub et dans
l'aperçu Markdown de VS Code.

| Quoi | Où |
|---|---|
| Fichier de la base | `~/Library/Application Support/StockScreener/stock_screener.sqlite` |
| Sauvegardes avant migration | `~/Library/Application Support/StockScreener/backups/` (10 dernières) |
| Schéma (source de vérité) | `backend/stock_screener/db/migrations/NNNN_*.sql` |
| Modèles Python (lecture / écriture) | `backend/stock_screener/db/models.py` |
| Calcul des positions et du PRU | `backend/stock_screener/domain/positions.py` |
| Référentiel des valeurs et recherche | voir [referentiel-valeurs.md](referentiel-valeurs.md) |
| Valorisation et performances (avec les cours) | voir [calculs.md](calculs.md) |
| Cours, taux de change et leur cache | voir [cours.md](cours.md) |
| Saisie manuelle et import des avis PDF | voir [import.md](import.md) |
| Vue d'ensemble (affichage) | voir [vue-ensemble.md](vue-ensemble.md) |
| Analyse d'une action (consultées récemment) | voir [analyse.md](analyse.md) |

**Historique du schéma :**

| Version | Script | Contenu |
|---|---|---|
| 1 | `0001_initial.sql` | Toutes les tables de base |
| 2 | `0002_referential.sql` | ISIN facultatif, `search_name`, `listing.market` et `listing.source`, table `app_meta` |
| 3 | `0003_fx_bar.sql` | Table `fx_bar` : cache des taux de change EUR/devise |
| 4 | `0004_trade_date_known.sql` | `trade.date_known` : ouverture saisie sans date |
| 5 | `0005_recent_view.sql` | Table `recent_view` : valeurs consultées récemment dans l'Analyse |
| 6 | `0006_drawing.sql` | Table `drawing` : tracés du graphique de l'Analyse, par valeur |
| 7 | `0007_fundamentals.sql` | Tables `fundamentals_fetch` et `fundamental_value` : comptes annuels de la Recherche avancée (cache) |
| 8 | `0008_announcements.sql` | Tables `announcement`, `insider_trade`, `announcement_fetch`, `announcement_settings` : annonces de la Recherche avancée (cache) |
| 9 | `0009_ai.sql` | Tables `document_text` (texte des PDF de résultats, cache) et `ai_summary` (dernière synthèse IA par valeur) |

---

## 1. Les tables et leurs liens

```mermaid
erDiagram
    account ||--o{ trade : "contient"
    account ||--o{ ttf : "est débité de"
    instrument ||--o{ listing : "est cotée sur"
    instrument ||--o{ trade : "concerne"
    instrument ||--o{ ttf : "concerne"
    listing |o--o{ trade : "place d'exécution"
    listing ||--o{ price_bar : "cours"
    pocket ||--o{ pocket_member : ""
    instrument ||--o{ pocket_member : ""
    instrument ||--o| recent_view : "consultée"
    instrument ||--o{ drawing : "tracés"
    instrument ||--o| fundamentals_fetch : "comptes lus"
    instrument ||--o{ fundamental_value : "postes"
    instrument ||--o{ announcement : "annonces"
    announcement ||--o{ insider_trade : "transactions"
    instrument ||--o{ announcement_fetch : "lectures"
    instrument ||--o| announcement_settings : "réglages"
    instrument ||--o| ai_summary : "synthèse IA"
    app_meta {
        text key PK "referential.euronext.refreshed_at"
        text value
    }
    fx_bar {
        text currency PK "USD, GBP..."
        text interval PK "5m | 1d"
        text ts PK "UTC"
        real close "USD pour 1 EUR"
    }

    account {
        int id PK
        text broker "fortuneo"
        text number "n° de compte"
        text kind "PEA | CTO"
        text label
    }
    instrument {
        int id PK
        text isin UK "FR0000121667 (NULL si inconnu)"
        text name "ESSILORLUXOTTICA"
        text kind "STOCK | ETF | OTHER"
        text country "FR"
        text search_name "essilorluxottica (normalisé)"
    }
    listing {
        int id PK
        int instrument_id FK
        text mic "XPAR, XAMS, XNAS..."
        text ticker UK "EL.PA (NULL = non résolu)"
        text currency "EUR, USD..."
        int is_pricing "1 = cotation de référence"
        text market "Euronext Paris, NASDAQ..."
        text source "EURONEXT | YAHOO | MANUAL"
    }
    trade {
        int id PK
        int account_id FK
        int instrument_id FK
        int listing_id FK "facultatif"
        text kind "OPENING | BUY | SELL"
        text executed_at "UTC"
        int time_known "0 = date seule"
        int date_known "0 = ouverture sans date"
        decimal quantity
        decimal price "devise de cotation"
        text currency
        decimal fx_rate "devise pour 1 EUR"
        decimal gross_eur
        decimal fees_eur
        decimal net_eur "fait foi pour le PRU"
        text source "MANUAL | FORTUNEO_PDF"
        text source_ref "Référence Fortuneo"
    }
    ttf {
        int id PK
        int account_id FK
        int instrument_id FK
        date trade_date "jour de Paris"
        decimal quantity
        decimal base_eur
        decimal rate "0.004"
        decimal amount_eur
    }
    pocket {
        int id PK
        text name UK
        int sort_order
    }
    pocket_member {
        int pocket_id PK
        int instrument_id PK
    }
    recent_view {
        int instrument_id PK
        text viewed_at "UTC"
    }
    drawing {
        int id PK
        int instrument_id FK
        text kind "TREND | HLINE"
        int t1 "secondes UTC"
        real p1
        int t2
        real p2
    }
    fundamentals_fetch {
        int instrument_id PK
        text ticker
        text source "yfinance"
        text currency "devise des comptes"
        text sector
        text industry
        text fetched_at "UTC, dernière lecture réussie"
        text attempted_at "UTC"
        text error
    }
    fundamental_value {
        int instrument_id PK
        text period_end PK "2025-12-31"
        text metric PK "revenue, ebitda..."
        real value
        int estimated "0 | 1"
    }
    announcement {
        int id PK
        int instrument_id FK
        text source "INFO_FINANCIERE | GOOGLE_NEWS | YAHOO | AMF"
        text external_id "unique par valeur et source"
        text published_at "UTC"
        text category "RESULTS | RELEASE | PRESS | SECURITY | INSIDER"
        text subtype
        text title
        text publisher
        text url
        text alt_url "version anglaise"
        text language
        int pending "0 | 1"
    }
    insider_trade {
        int announcement_id PK
        int seq PK
        text person
        text nature "Acquisition, Cession..."
        text trade_date
        real price
        real volume
        text currency
        text instrument
        int plan "0 | 1"
    }
    announcement_fetch {
        int instrument_id PK
        text source PK
        text fetched_at "UTC"
        text attempted_at "UTC"
        text error
    }
    document_text {
        text url PK "PDF de résultats"
        text fetched_at "UTC"
        text attempted_at "UTC"
        int pages
        text text
        text error
    }
    ai_summary {
        int instrument_id PK
        text dossier_hash "empreinte des données"
        text model "qwen3:30b"
        text created_at "UTC"
        text content "Markdown"
    }
    announcement_settings {
        int instrument_id PK
        text press_name "nom recherché"
        text amf_issuer_id "jeton AMF"
        text amf_issuer_name
        text amf_checked_at "UTC"
    }
    price_bar {
        int listing_id PK
        text interval PK "5m | 1d (1wk inutilisé)"
        text ts PK "UTC"
        real open
        real high
        real low
        real close
        int volume
    }
```

**En résumé :**
- **`instrument`** = *une valeur* (identifiée par son ISIN quand on le connaît).
  **`listing`** = *où elle se cote* (une place, un ticker, une devise). La position est
  calculée par instrument : acheter à Paris et revendre à Francfort, c'est la même ligne.
- `instrument` contient **tout le référentiel** (≈ 1 800 valeurs Euronext + celles ajoutées
  depuis Yahoo), pas seulement les valeurs détenues : ce sont les transactions qui disent ce
  que tu possèdes.
- L'ISIN est **facultatif** : une valeur trouvée par son nom sur Yahoo n'en a pas de fiable.
  Il est complété plus tard (liste Euronext, avis Fortuneo).
- Une seule cotation par valeur a `is_pricing = 1` : c'est elle qui fournit les cours.
- **`app_meta`** : petites informations internes en clé / valeur (date de la dernière mise à
  jour du référentiel…).
- **`trade`** est le journal. Aucune table ne stocke de quantité ni de PRU : ils sont
  **toujours recalculés** à partir du journal (voir §4). Il est alimenté par la saisie
  manuelle et l'import des avis (voir [import.md](import.md)). `date_known = 0` marque une
  ouverture saisie sans date : `executed_at` est alors l'instant de la saisie.
- **`recent_view`** : les valeurs ouvertes dans l'Analyse, une ligne par valeur, 12 au plus
  (voir [analyse.md](analyse.md)). Simple historique de navigation, sans effet sur les calculs.
  Ces valeurs sont aussi tenues à jour par le rafraîchissement des cours.
- **`drawing`** : les tracés du graphique de l'Analyse (lignes de tendance, lignes
  horizontales), par valeur. Instants en secondes UTC, prix en devise de cotation ; un
  `CHECK` impose les champs remplis selon le type. Supprimés avec leur valeur.
- **`fundamentals_fetch`** et **`fundamental_value`** : cache des comptes annuels de la
  Recherche avancée (un poste par exercice, montant brut en `REAL` dans la devise des
  comptes ; `estimated = 1` pour un poste recalculé). Relus au plus une fois par semaine ;
  on peut les vider sans rien perdre (voir [recherche.md](recherche.md)).
- **`announcement`**, **`insider_trade`**, **`announcement_fetch`** : cache des annonces
  (informations réglementées, presse, déclarations des dirigeants) et de leur dernière
  lecture par source. On peut les vider : tout est relu à la prochaine ouverture (les PDF
  de l'AMF par lots de 12). **`announcement_settings`** garde le nom recherché dans la presse
  quand tu l'as modifié, et la société retrouvée à l'AMF (voir [annonces.md](annonces.md)).
- **`document_text`** : texte extrait des PDF de résultats pour l'analyse IA, **par URL** (les
  lignes d'`announcement` sont remplacées à chaque lecture, leur id change). Cache sans
  limite de durée (un document publié ne change plus) ; on peut le vider.
  **`ai_summary`** : la dernière synthèse IA de chaque valeur, avec l'empreinte des données
  envoyées au modèle (voir [ia.md](ia.md)).
- **`ttf`** est à part, car l'avis de TTF ne référence aucun ordre (une ligne par valeur et
  par jour).
- **`price_bar`** et **`fx_bar`** ne sont qu'un cache : on peut les vider sans rien perdre.
  Cours non ajustés des dividendes ; dates des barres quotidiennes à `T00:00:00Z`.
  L'hebdo est calculé à partir du quotidien (voir [cours.md](cours.md)).

### Qui écrit quoi

```mermaid
flowchart LR
    PDF["Avis d'opérations PDF"] -->|import| T[(trade)]
    TTFPDF["Avis de TTF PDF"] -->|import| X[(ttf)]
    SAISIE["Saisie manuelle"] -->|OPENING, BUY, SELL| T
    EN["Liste Euronext"] -->|mise à jour| I[(instrument)] & L[(listing)]
    YH["Recherche Yahoo"] -->|ajout à la demande| I & L
    PDF -->|ISIN → valeur| I
    SAISIE -->|recherche| I
    YF["yfinance"] -->|cours| B[(price_bar)]
    YF -->|taux EUR/devise| FX[(fx_bar)]
    UI["Écran Poches<br/>(pockets/service.py)"] -->|création, modification, suppression| P[(pocket / pocket_member)]
    SAISIE -->|cases « Poches »| P
    AN["Écran Analyse<br/>(analysis/service.py)"] -->|ouverture d'une fiche| RV[(recent_view)]
    AN -->|outils de tracé| DR[(drawing)]
    YF -->|comptes annuels| FV[(fundamentals_fetch / fundamental_value)]
    NEWS["info-financiere.gouv.fr<br/>Google Actualités, Yahoo<br/>AMF (BDIF)"] -->|annonces| AN2[(announcement / insider_trade)]
    T & X --> CALC{{"domain/positions.py"}}
    CALC --> POS["Positions : quantité, PRU,<br/>coût, plus-value réalisée"]
```

---

## 2. Conventions de stockage

SQLite n'a ni type décimal ni type date. Tout ce qui doit être exact est stocké **en texte** :

| Donnée | Stockée comme | Exemple | Pourquoi |
|---|---|---|---|
| Montant, quantité, cours, taux | texte (`Decimal`) | `'1054.28'` | Pas d'erreur d'arrondi des flottants |
| Horodatage | texte UTC | `'2026-11-20T15:49:47Z'` | Triable, sans ambiguïté d'heure d'été |
| Date seule | texte | `'2026-11-20'` | |
| Booléen | entier | `0` / `1` | |
| Énumération | texte + `CHECK` | `'BUY'` | Lisible dans un outil SQL |
| Cours en cache (`price_bar`) | `REAL` | `175.1` | Donnée de marché, pas comptable |
| Comptes annuels en cache (`fundamental_value`) | `REAL` | `80807000000.0` | Donnée de source, pas comptable |
| Prix et volumes des déclarations (`insider_trade`) | `REAL` | `94.4926` | Donnée de source, pas comptable |

Les garde-fous sont dans le code (`db/types.py`) :
- un montant passé en `float` est **refusé** : il faut utiliser `Decimal` ;
- un horodatage sans fuseau est **refusé**. Les heures des avis sont celles de Paris et sont
  converties en UTC à l'écriture : 16:49:47 à Paris le 20/11 devient `15:49:47Z`.

Et dans la base :
- les **clés étrangères sont activées** (`PRAGMA foreign_keys = ON`) : impossible de créer une
  transaction sur une valeur inexistante ;
- `UNIQUE (account_id, source, source_ref)` empêche **d'importer deux fois le même ordre**.
  Les saisies manuelles (`source_ref` NULL) n'y sont pas soumises ;
- `UNIQUE (account_id, instrument_id, trade_date)` fait de même pour la TTF ;
- le mode **WAL** permet de lire pendant une écriture (rafraîchissement des cours).

---

## 3. Migrations : faire évoluer le schéma

Le schéma est défini **uniquement** par les scripts SQL numérotés. SQLite garde le numéro de
version dans son en-tête (`PRAGMA user_version`).

```mermaid
flowchart TD
    A([Lancement de l'app]) --> B{Fichier .sqlite<br/>existe ?}
    B -- non --> C[Base vide, version 0]
    B -- oui --> D[Lire user_version]
    C --> E{Migrations en attente ?}
    D --> F{version > celle<br/>de l'app ?}
    F -- oui --> G[/Erreur : base plus récente<br/>que l'application/]
    F -- non --> E
    E -- non --> OK([Base prête])
    E -- oui --> H{Base déjà<br/>utilisée ? version > 0}
    H -- oui --> I[Copie dans backups/]
    H -- non --> J
    I --> J["Pour chaque script NNNN :<br/>BEGIN → SQL → contrôle des clés étrangères<br/>→ user_version = NNNN → COMMIT"]
    J -- "échec (SQL ou clé rompue)" --> K[/ROLLBACK : la base reste<br/>à la version précédente/]
    J -- succès --> OK
```

**Règles :**
1. On **ne modifie jamais** un script déjà livré. Pour changer le schéma, on ajoute
   `0002_nom.sql`, `0003_…` (numérotation continue, vérifiée au démarrage).
2. On met à jour `db/models.py` dans le même commit. Le test `test_models_match_sql_schema`
   échoue si les deux divergent.
3. Chaque script s'exécute dans une transaction : une migration est appliquée entièrement ou
   pas du tout.
4. Pendant une migration, les clés étrangères sont désactivées (pour pouvoir reconstruire une
   table), puis **vérifiées** (`PRAGMA foreign_key_check`) avant de valider : une migration
   qui laisserait une référence cassée est annulée.

**Exemple simple :** ajouter une colonne (une couleur aux poches).

```sql
-- backend/stock_screener/db/migrations/0003_pocket_color.sql
ALTER TABLE pocket ADD COLUMN color TEXT;
```
```python
# db/models.py, classe Pocket
color: str | None = None
```

**Exemple réel, plus délicat :** `0002` rend `instrument.isin` facultatif. SQLite ne sait pas
retirer un `NOT NULL` avec `ALTER TABLE` : il faut **reconstruire la table**.

```mermaid
flowchart LR
    A["CREATE TABLE instrument_new<br/>(nouvelle définition)"] --> B["INSERT INTO instrument_new<br/>SELECT … FROM instrument"]
    B --> C["DROP TABLE instrument"]
    C --> D["ALTER TABLE instrument_new<br/>RENAME TO instrument"]
    D --> E{"foreign_key_check"}
    E -- ok --> F([COMMIT])
    E -- "référence cassée" --> G([ROLLBACK])
```

Les `id` sont recopiés à l'identique : les cotations, transactions et poches qui pointent vers
`instrument` restent valides. Le test `test_migration_0002_keeps_v1_data` le vérifie sur une
base en version 1 remplie.

**Restaurer une sauvegarde :** quitter l'app, puis remplacer `stock_screener.sqlite` par un
fichier de `backups/` (le nom indique la version d'origine et la date).

**Inspecter la base à la main :**
```bash
sqlite3 ~/Library/Application\ Support/StockScreener/stock_screener.sqlite
sqlite> .tables
sqlite> SELECT kind, executed_at, quantity, net_eur FROM trade ORDER BY executed_at;
sqlite> SELECT i.name, l.ticker, l.market FROM instrument i
   ...>   JOIN listing l ON l.instrument_id = i.id AND l.is_pricing WHERE i.search_name LIKE '%essilor%';
sqlite> SELECT * FROM app_meta;
```
Ou avec une interface graphique, comme [DB Browser for SQLite](https://sqlitebrowser.org/).

---

## 4. Calcul des positions et du PRU

`compute_positions(trades, ttfs, as_of=None)` est une fonction **pure** : elle ne lit pas la
base, elle reçoit des événements et renvoie les positions. On peut donc la rejouer à
n'importe quelle date (`as_of`), ce qui servira aux graphiques de performance historique.

### Méthode : coût moyen pondéré, frais inclus

```mermaid
flowchart TD
    S([Transactions + TTF d'une valeur]) --> R[Répartir chaque TTF sur les achats<br/>de ce jour-là, au prorata des montants]
    R --> O[Trier : heure d'exécution → référence → id]
    O --> L{Événement suivant}
    L -- "OPENING / BUY" --> A["qté += q<br/>coût += net + TTF répartie"]
    L -- SELL --> V{"q > qté détenue ?"}
    V -- oui --> AN[Anomalie OVERSOLD :<br/>historique incomplet]
    AN --> V2
    V -- non --> V2["part = coût × q / qté<br/>plus-value réalisée += net − part<br/>qté −= q ; coût −= part"]
    V2 --> Z{"qté = 0 ?"}
    Z -- oui --> RZ[coût = 0 : le prochain achat<br/>repart d'un PRU neuf]
    Z -- non --> L
    RZ --> L
    L -- "TTF sans achat" --> T[Anomalie TTF_WITHOUT_BUY<br/>+ ajoutée au coût en fin de journée]
    T --> L
    A --> L
    L -- fin --> P(["PRU = coût / qté"])
```

**Une vente ne change pas le PRU** : elle retire du coût la part des titres vendus.

### Exemples tirés de tes avis

**EssilorLuxottica, achat + TTF :**

| | Quantité | Coût (€) | PRU (€) |
|---|---|---|---|
| Achat 20/11 16:49, net 1 054,28 € | 6 | 1 054,28 | 175,71 |
| + TTF du 20/11 : 4,20 € | 6 | **1 058,48** | **176,41** |

**NEBIUS, vente puis rachat le même jour** (en supposant 11 titres ouverts à 70 €) :

| | Quantité | Coût (€) | PRU (€) | Plus-value réalisée |
|---|---|---|---|---|
| Ouverture | 11 | 770,00 | 70,00 | |
| Vente 15:48, net 779,91 € | 0 | 0 | — | **+9,91 €** |
| Achat 19:40, net 691,13 € | 9 | 691,13 | **76,79** | |

Dans l'ordre inverse (achat avant vente), on aurait 20 titres à un PRU mélangé et une autre
plus-value : c'est pourquoi l'heure d'exécution des PDF compte.

### Règles de tri

1. Heure d'exécution (UTC).
2. À heure égale : la `Référence` de l'ordre.
3. Une **ouverture saisie sans heure** est placée à 00:00, heure de Paris : avant toute
   transaction du même jour.

### Anomalies

Elles sont signalées sur la position, jamais corrigées en silence :

| Anomalie | Cause probable | Effet sur le calcul |
|---|---|---|
| `OVERSOLD` | Vente de plus de titres que détenus : historique manquant | Seule la part connue est soldée ; la position est marquée « incomplète » |
| `TTF_WITHOUT_BUY` | TTF importée sans l'avis d'achat du même jour | Ajoutée au coût (ou en charge si la position est soldée) |

**Hors périmètre pour l'instant :** divisions d'actions et autres opérations sur titres,
dividendes, solde espèces. Le champ `trade.kind` permettra de les ajouter par migration.
