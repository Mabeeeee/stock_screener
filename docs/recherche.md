# Recherche avancée : santé financière

L'écran `#/recherche/<id>`, ouvert depuis la fiche d'une valeur (Analyse › **Recherche
avancée**), montre la santé financière de la société sur ses **derniers exercices annuels** :
les comptes (chiffre d'affaires, EBITDA, résultat net, dette nette, free cash-flow…) et les
indicateurs qui en découlent (marges, levier, croissance, rentabilité).

La carte **Valorisation** donne capitalisation, valeur d'entreprise, PER, VE/EBITDA,
rendements et cours / actif net, à chaque clôture d'exercice et au dernier cours (§5 bis).

Sous la santé financière, la carte **Annonces** liste les communiqués, la presse et les
déclarations des dirigeants des 6 derniers mois : voir [annonces.md](annonces.md).

Le bouton **Analyse IA** ouvre à droite un panneau où un modèle de langage commente la valeur
à partir de toutes ces données : voir [ia.md](ia.md).

| Quoi | Où |
|---|---|
| Page | `frontend/src/routes/Research.svelte` |
| Graphique d'évolution (SVG) | `frontend/src/lib/components/FundamentalsChart.svelte` |
| Libellés, définitions, formats, chiffres clés, géométrie du graphique (fonctions pures) | `frontend/src/lib/research.ts` (+ `research.test.ts`) |
| Routes HTTP | `backend/stock_screener/api/research.py` |
| Cache, rafraîchissement, mise en forme de la réponse | `backend/stock_screener/research/service.py` |
| Indicateurs dérivés, profils, levier (Python pur) | `backend/stock_screener/domain/fundamentals.py` |
| Valorisation : multiples, divisions d'actions, conversion de devise (Python pur) | `backend/stock_screener/domain/multiples.py` |
| Interface de la source | `backend/stock_screener/providers/fundamentals.py` |
| Source yfinance (libellés, secours, recalculs) | `backend/stock_screener/providers/yfinance_fundamentals.py` |
| Tables | `fundamentals_fetch`, `fundamental_value` (migration `0007`, voir [base-de-donnees.md](base-de-donnees.md)) |
| Tests | `tests/test_research.py` (sans réseau, + un test `network`), `tests/test_multiples.py` |

---

## 1. Mise en page

```text
┌ Santé financière ─────────────────────────────────────────────────────────┐
│ [SOI] SOITEC                                                 [Actualiser] │
│       Santé financière · Retour à la fiche                                │
│                                                                           │
│ Chiffre d'affaires   CA : croissance       Marge d'EBITDA  Dette nette /  Free cash-flow │
│ 592,3 M€             annuelle moyenne      18,9 %          EBITDA         74,3 M€        │
│                      −18,4 % (2022/23 →    Trésorerie nette                              │
│                      2025/26)                                                            │
└───────────────────────────────────────────────────────────────────────────┘
┌ Évolution  en EUR ─────────────────────────────── [Chiffre d'affaires ▾] ┐
│ Chiffre d'affaires de l'exercice…                                         │
│   1,1 Md€                                                                 │
│   ████     977,9 M€   890,9 M€                                            │
│   ████     ████       ████       592,3 M€                                 │
│   ████     ████       ████       ████                                     │
│ ──────────────────────────────────────────── (zéro)                       │
│  2022/23   2023/24    2024/25    2025/26                                  │
└───────────────────────────────────────────────────────────────────────────┘
┌ Comptes annuels  en EUR ──────────────────────────────────────────────────┐
│ Poste                    2022/23   2023/24   2024/25   2025/26            │
│ Chiffre d'affaires     1,1 Md€   977,9 M€  890,9 M€  592,3 M€            │
│ EBITDA                   378,0 M€  349,3 M€  288,5 M€  112,2 M€           │
│ …                                                                         │
│ Dette nette             −230,4 M€* …                                       │
└───────────────────────────────────────────────────────────────────────────┘
┌ Indicateurs ──────────────────────────────────────────────────────────────┐
│ Croissance du CA          n.s.     −10,2 %   −8,9 %   −33,5 %             │
│ Marge d'EBITDA            34,7 %   35,7 %    32,4 %   18,9 %              │
│ Dette nette / EBITDA      −0,6×    −0,4×     −0,4×    −1,3×   (en vert)   │
│ …                                                                         │
│ Notes : croissance moyenne, seuils du levier, non applicable, *, source   │
└───────────────────────────────────────────────────────────────────────────┘
┌ Valorisation  en EUR ─────────────────────────────────────────────────────┐
│ Au cours de clôture…   2022      2023      2024      2025    │ Actuel     │
│ Capitalisation        52,6 Md€  64,9 Md€  56,1 Md€  66,7 Md€ │ 65,7 Md€   │
│ PER                   12,3×     13,8×     11,5×     13,6×    │ 13,4×      │
│ VE / EBITDA            6,7×      6,6×      5,9×      6,3×    │  6,2×      │
│ Rendement FCF         11,2 %    11,1 %    13,7 %    12,0 %   │ 12,2 %     │
│ …                                                                         │
│ Notes : cours utilisé pour « Actuel », règle des exercices, divisions     │
└───────────────────────────────────────────────────────────────────────────┘
```

- **Chiffres clés** : un sixième, le **PER au dernier cours** (le **cours / actif net** pour
  une banque ou un assureur).

- **Colonnes** : du plus ancien au plus récent exercice. Libellé `2025` pour une clôture en
  décembre, `2025/26` pour un exercice décalé (Soitec clôture fin mars). Une clôture en
  janvier (Nvidia) est rattachée à l'année précédente.
- **Montants** compacts dans la **devise des comptes** (`80,8 Md€`, `592,3 M€`), qui peut
  différer de la devise de cotation. Jamais convertis.
- **Survol d'un libellé** : sa définition (infobulle, textes dans `research.ts`).
- **`*`** : poste recalculé faute d'être fourni par la source (voir §3).
- **`n.s.`** : non significatif, quand le dénominateur est nul ou négatif ou qu'il manque une donnée.
- **`—`** : poste non fourni par la source pour cet exercice.
- Sans valeur dans l'URL (`#/recherche`), l'écran invite à passer par l'Analyse.

### Graphique d'évolution

- **Une barre par exercice** pour l'indicateur choisi (4 points : des barres se lisent mieux
  qu'une courbe). Valeur écrite au-dessus de chaque barre ; `n.d.` si elle manque.
- **Choix de l'indicateur** : la liste en haut à droite (groupes « Comptes »,
  « Indicateurs » et « Valorisation », seulement les lignes qui ont au moins une valeur), ou un **clic sur un
  libellé** des tableaux (la ligne affichée est en bleu). Le choix est gardé en passant
  d'une valeur à l'autre s'il existe pour la nouvelle ; sinon on revient à la première ligne.
- **Échelle** : le zéro est toujours dans l'échelle (une barre se lit depuis zéro). Barres
  négatives sous le zéro, en orange (`--color-down`) ; positives en bleu (`--color-accent`).
- **Survol d'une colonne** : les autres barres s'estompent, infobulle avec l'exercice, la
  valeur et, pour un montant, la variation sur un an.
- Pas d'axe gradué : les valeurs sont écrites sur les barres, et les tableaux en dessous
  donnent tous les chiffres (vue tableau du graphique).
- Pour une ligne de **valorisation**, une barre de plus : « Actuel » (au dernier cours).
- Géométrie calculée par `barLayout` / `barPath` (`research.ts`, testées) ; la variation
  sur un an de l'infobulle (`yearOnYear`) n'est qu'un affichage, comme pour les cours.

### États particuliers

| `status` | Cas | Affichage |
|---|---|---|
| `ok` | Comptes lus | Chiffres clés, comptes, indicateurs |
| `empty` | La source n'a rien (ETF, valeur peu suivie) | « Aucun compte publié par la source » |
| `no_ticker` | Valeur sans cotation de référence | « Pas de ticker pour cette valeur » |
| `unavailable` | Jamais lus et source injoignable | « Comptes pas encore lus », bouton Actualiser |

Si la dernière lecture a échoué alors qu'un cache existe, le cache est affiché avec un
avertissement (« Comptes affichés depuis le cache : dernière lecture en échec… »).

---

## 2. La source : yfinance

Gratuite, déjà utilisée pour les cours. On interroge, pour le ticker de la cotation de
référence (`listing.is_pricing`) :
`get_income_stmt`, `get_balance_sheet`, `get_cashflow` (annuels) et `info` (devise des
comptes, secteur, industrie). Environ 1 à 3 secondes par valeur.

**Ce qu'il faut savoir :**
- **4 exercices utiles** : Yahoo renvoie 5 colonnes, la plus ancienne est vide. La croissance
  annuelle moyenne porte donc sur 3 ans.
- **Pas de trimestriel pour les valeurs françaises** (elles publient des semestres, que Yahoo
  ne fournit pas toujours). On reste sur l'annuel ; plus de profondeur demandera une source
  payante (FMP, EODHD… voir « Plus tard » dans le README).
- **Libellés variables** : pour les valeurs françaises, `TotalRevenue` et `EBITDA` manquent ;
  `OperatingRevenue` et `NormalizedEBITDA` sont là. Chaque poste a une liste de libellés
  essayés **exercice par exercice** (un libellé peut manquer une seule année : chez LVMH,
  `CommonStockDividendPaid` manque en 2025, `CashDividendsPaid` prend le relais).
- **Définitions standardisées par Yahoo** : elles peuvent différer de celles de la société
  (dette nette hors ou avec loyers, free cash-flow avant remboursement des loyers IFRS 16…).
  C'est rappelé sous les tableaux.
- `info` est fragile : s'il échoue, les comptes sont gardés sans secteur (profil industriel).

| Poste (clé) | Libellés Yahoo, par ordre de préférence | Remarque |
|---|---|---|
| `revenue` | `TotalRevenue`, `OperatingRevenue` | Banques : revenus totaux Yahoo, plus larges que le PNB publié |
| `ebitda` | `EBITDA`, `NormalizedEBITDA` | Hors éléments exceptionnels |
| `ebit` | `EBIT`, `OperatingIncome` | Résultat opérationnel |
| `net_income` | `NetIncomeCommonStockholders`, `NetIncome` | Part du groupe d'abord |
| `operating_cash_flow` | `OperatingCashFlow` | |
| `capex` | `CapitalExpenditure` | Négatif chez Yahoo, gardé **en positif** |
| `free_cash_flow` | `FreeCashFlow` | Sinon recalculé (§3) |
| `total_debt` | `TotalDebt` | Loyers compris |
| `leases` | `CapitalLeaseObligations` | Dettes de loyers IFRS 16 |
| `cash` | `CashCashEquivalentsAndShortTermInvestments`, `CashAndCashEquivalents` | |
| `net_debt` | `NetDebt` | Sinon recalculée (§3) |
| `equity` | `CommonStockEquity`, `StockholdersEquity` | Part du groupe |
| `total_assets` | `TotalAssets` | |
| `net_interest_income` | `NetInterestIncome` | Affiché pour les banques et assureurs |
| `dividends_paid` | `CommonStockDividendPaid`, `CashDividendsPaid` | Gardé **en positif** |
| `shares` | `OrdinarySharesNumber`, `ShareIssued` | Hors autodétention ; sert au BPA |

Un exercice n'est gardé que s'il a un chiffre d'affaires ou un résultat net.

### Autres sources envisagées

- **ESEF / filings.xbrl.org** : rapports annuels officiels (XBRL), gratuits, depuis 2020.
  Fiables, mais l'EBITDA n'est pas une rubrique IFRS et chaque société nomme ses postes à sa
  façon. Piste pour vérifier ou compléter plus tard.
- **FMP, EODHD** (payants) : 10 ans et plus, trimestriel, données homogènes.

Changer de source = écrire une autre implémentation de `FundamentalsProvider` (une méthode,
`annual(ticker) -> Statements`) et la passer à `create_app(fundamentals_provider=...)`.

---

## 3. Postes recalculés

Quand la source ne fournit pas le poste pour un exercice, il est recalculé et marqué `*`
(colonne `estimated` en base) :

| Poste | Calcul | Exemple |
|---|---|---|
| Dette nette | dette brute − dettes de loyers − trésorerie | Soitec : 612 − 192 − 563 = −143 M€ (trésorerie nette) |
| Free cash-flow | flux d'exploitation − investissements | |

La dette nette recalculée suit la définition de Yahoo (hors loyers). Négative = trésorerie
nette.

---

## 4. Profils : industriel ou financier

Le profil vient de l'industrie Yahoo (`domain/fundamentals.py`, `profile_of`) :

| Industrie | Profil |
|---|---|
| `Banks - …` | financier |
| `Insurance - …` (sauf `Insurance Brokers`) | financier |
| tout le reste, ou inconnue | industriel |

Pour une banque, la dette est la matière première, et l'EBITDA comme le free cash-flow
n'ont pas de sens. Ces lignes sont déclarées **non applicables** (listées sous les
indicateurs) et remplacées par ce qui reste parlant :

| | Industriel | Financier |
|---|---|---|
| **Comptes** | CA, EBITDA, résultat opérationnel, résultat net, flux d'exploitation, investissements, free cash-flow, dette nette, dette brute (dont loyers), trésorerie, capitaux propres, dividendes versés | Revenus, marge nette d'intérêts, résultat net, fonds propres, total de bilan, dividendes versés |
| **Indicateurs** | croissance du CA, marge d'EBITDA, marge opérationnelle, marge nette, dette nette / EBITDA, FCF / RN, investissements / CA, ROE, BPA, dividendes / RN | croissance des revenus, marge nette, ROE, fonds propres / total de bilan, BPA, dividendes / RN |
| **Chiffres clés** | CA, croissance moyenne, marge d'EBITDA, dette nette / EBITDA, free cash-flow | revenus, croissance moyenne, résultat net, ROE, fonds propres / bilan |
| **Non applicable** | — | EBITDA, dette nette, free cash-flow, marge d'EBITDA, dette nette / EBITDA, FCF / RN, investissements / CA |

**Plus tard** : des indicateurs propres aux banques (PNB publié, coût du risque, coefficient
d'exploitation, ratio CET1). Yahoo ne fournit pas les ratios réglementaires.

---

## 5. Indicateurs dérivés

Calculés par le backend (`domain/fundamentals.py`), un par exercice. Le navigateur ne fait
que les mettre en forme.

| Indicateur | Calcul | Non significatif si |
|---|---|---|
| Croissance du CA | CA N / CA N−1 − 1 | 1er exercice, exercices non consécutifs, CA N−1 ≤ 0 |
| Marge d'EBITDA | EBITDA / CA | CA ≤ 0 |
| Marge opérationnelle | résultat opérationnel / CA | CA ≤ 0 |
| Marge nette | résultat net / CA | CA ≤ 0 |
| Dette nette / EBITDA | dette nette / EBITDA | EBITDA ≤ 0 (négatif gardé : trésorerie nette) |
| FCF / résultat net | free cash-flow / résultat net | RN ≤ 0 |
| Investissements / CA | investissements / CA | CA ≤ 0 |
| ROE | résultat net / capitaux propres | capitaux propres ≤ 0 |
| Fonds propres / total de bilan | capitaux propres / total des actifs | total ≤ 0 |
| BPA | résultat net / nombre d'actions | nombre d'actions ≤ 0 (BPA négatif gardé) |
| Dividendes / RN | dividendes versés dans l'exercice / RN de l'exercice | RN ≤ 0 |

**Croissance annuelle moyenne du CA** (chiffres clés et notes) :
`(CA final / CA initial)^(1/n) − 1`, entre le premier et le dernier exercice ayant un CA,
`n` = nombre d'années entre les deux clôtures (3 pour 4 exercices). Non significative s'il
y a moins de 2 exercices, ou si le CA initial est ≤ 0.

**Dividendes / RN** est une approximation du taux de distribution : les dividendes payés
dans l'exercice sont souvent ceux de l'exercice précédent (acompte compris chez certaines
sociétés).

### Code couleur

| Indicateur | Vert | Neutre | Orange |
|---|---|---|---|
| Dette nette / EBITDA | trésorerie nette ou < 2× (« confortable ») | 2 à 3,5× (« à surveiller ») | > 3,5× (« tendu ») |
| Croissance | ≥ 0 | | < 0 |
| Marges, ROE, BPA… | | ≥ 0 | < 0 |
| Montants | | | négatifs (sauf la dette nette, dont le signe se lit avec le levier) |

Seuils dans `domain/fundamentals.py` (`LEVERAGE_LOW`, `LEVERAGE_HIGH`).

---

## 5 bis. Valorisation

Calculée par le backend (`domain/multiples.py`), dans la **devise des comptes** :

| Ligne | Calcul | Profil | n.s. si |
|---|---|---|---|
| Capitalisation (montant) | cours × nombre d'actions | tous | pas de cours ou d'actions |
| Valeur d'entreprise (montant) | capitalisation + dette nette | industriel | dette nette manquante |
| PER | capitalisation / résultat net (= cours / BPA) | tous | RN ≤ 0 |
| VE / EBITDA | valeur d'entreprise / EBITDA | industriel | EBITDA ≤ 0 ou VE ≤ 0 |
| Rendement FCF | free cash-flow / capitalisation | industriel | — (négatif gardé) |
| Cours / actif net | capitalisation / capitaux propres | tous | capitaux propres ≤ 0 |
| Rendement du dividende | dividendes versés dans l'exercice / capitalisation | tous | — |

Pour une banque ou un assureur, valeur d'entreprise, VE/EBITDA et rendement FCF sont
**non applicables** (comme l'EBITDA et le free cash-flow).

**Quel cours ?**
- **Par exercice** : la dernière clôture de Bourse à la date de clôture des comptes (au plus
  10 jours avant, sinon `n.s.`). L'historique quotidien en cache couvre 5 ans : les 4
  exercices sont couverts si la valeur est suivie (consultée, détenue ou dans une poche).
- **Actuel** : le dernier cours (comme la fiche), avec les comptes et le nombre d'actions du
  **dernier exercice publié** (approximation : rachats ou émissions depuis la clôture ignorés).

**Divisions d'actions** : Yahoo ajuste les cours passés après une division, pas le nombre
d'actions des comptes. Si le rapport entre le nombre d'actions d'un exercice et celui du
dernier exercice est proche d'un entier ≥ 2 (ou de son inverse), à 5 % près, c'est lu comme
une division et le nombre d'actions du dernier exercice est utilisé. Une augmentation de
capital ordinaire (+30 %) n'est pas touchée.

**Devises** : le cours (devise de cotation, `GBp` ramené en livres) est converti dans la
devise des comptes en passant par l'euro, avec les taux `fx_bar` (« unités pour 1 € ») du jour
de la clôture (ou du dernier jour connu, au plus 15 jours, pour « Actuel »). Exemple : une
valeur cotée en euros dont les comptes sont en dollars. Sans taux en cache, la valorisation
est `n.s.` avec une note ; la synchronisation des cours ajoute ensuite le taux de la devise
des comptes (`prices/service.py`, `_accounts_currencies`).

---

## 6. Cache et rafraîchissement

Les comptes ne changent que deux fois par an : pas de lien avec le rafraîchissement des
cours toutes les 5 minutes.

```mermaid
flowchart TD
    O[Ouverture de l'écran] --> T{Ticker ?}
    T -->|non| NT[status no_ticker]
    T -->|oui| A{Lecture réussie<br/>il y a moins de 7 jours ?}
    A -->|oui| C[Comptes en cache]
    A -->|non| R{Dernière tentative<br/>il y a moins de 15 min ?}
    R -->|oui| C
    R -->|non| Y[Lecture Yahoo]
    Y -->|succès| W[Remplace les comptes en cache] --> C
    Y -->|échec| E[Note l'erreur, garde le cache] --> C
    B[Bouton Actualiser] --> Y
```

- `MAX_AGE` = 7 jours, `RETRY_AFTER` = 15 minutes (`research/service.py`) : hors ligne, on
  n'interroge pas Yahoo à chaque ouverture.
- Si la cotation de référence change de ticker, le cache est relu.
- Une lecture réussie **remplace** tous les postes de la valeur (un exercice disparu de la
  source disparaît aussi du cache).
- La lecture se fait pendant la requête (FastAPI l'exécute dans un thread) : la première
  ouverture d'une valeur prend 1 à 3 secondes.

---

## 7. API

| Méthode | Route | Rôle |
|---|---|---|
| `GET` | `/api/research/instruments/{id}/fundamentals` | Santé financière ; relit la source si le cache a plus de 7 jours. 404 si la valeur est inconnue |
| `POST` | `/api/research/instruments/{id}/fundamentals/refresh` | Relit la source tout de suite (bouton Actualiser). Même réponse |

Réponse :

| Champ | Contenu |
|---|---|
| `instrument_id`, `name`, `ticker` | Identité |
| `status` | `ok`, `empty`, `no_ticker`, `unavailable` (§1) |
| `profile` | `industrial` ou `financial` (§4) |
| `sector`, `industry` | Selon la source |
| `currency` | Devise des comptes |
| `source`, `fetched_at` | Source et instant (UTC) de la dernière lecture réussie |
| `error` | Message de la dernière tentative en échec, sinon `null` |
| `years` | `[{period_end: "2025-12-31", label: "2025"}]`, du plus ancien au plus récent |
| `amounts` | `[{key, values, estimated}]` : postes du profil, dans l'ordre d'affichage ; `values[i]` pour `years[i]`, `null` si absent |
| `ratios` | `[{key, values, estimated}]` : ratios en fraction (`0.2` = 20 %), sauf `net_debt_to_ebitda` (en fois) et `eps` (devise des comptes) ; `null` = non significatif |
| `leverage` | Par exercice : `net_cash`, `low`, `moderate`, `high` ou `null` (financières, données manquantes) |
| `revenue_cagr` | `{value, years, first, last}` (libellés d'exercice) ou `null` |
| `not_applicable` | Clés non applicables au profil (comptes, indicateurs et valorisation) |
| `valuation` | `[{key, values, estimated}]` : lignes de valorisation du profil, une valeur par exercice ; montants en devise des comptes, multiples en fois, rendements en fraction |
| `valuation_current` | `{key: valeur}` : mêmes lignes au dernier cours |
| `market` | `{price, price_currency, as_of, converted, note}` : cours utilisé pour « Actuel » (`converted` : converti dans la devise des comptes ; `note` : pourquoi la valorisation est impossible), ou `null` sans cours |

---

## 8. Tests

`tests/test_research.py` :
- lecture de tableaux yfinance construits à la main : libellés de secours par exercice,
  colonne vide écartée, sorties de trésorerie en positif, postes recalculés ;
- indicateurs, cas limites (CA nul, pertes, exercices non consécutifs), croissance moyenne,
  levier, profils, libellés d'exercice ;
- cache : relecture après 7 jours, échec qui garde le cache, attente de 15 min, actualisation
  forcée, changement de ticker, banque ;
- routes ; et un test `network` (`make test-network`) qui vérifie que Yahoo renvoie encore
  les postes attendus pour LVMH.

`tests/test_multiples.py` : cours à une date, multiples par exercice et actuels, cas non
significatifs, divisions d'actions, conversions de devise, service (avec et sans taux de
change, banque, sans cours), synchronisation du taux de la devise des comptes.

`frontend/src/lib/research.test.ts` : formats (montants compacts, %, ×, par action),
couleurs, libellés par profil, chiffres clés, options et géométrie du graphique, barre
« Actuel » de la valorisation.
