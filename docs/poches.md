# Poches

Une poche regroupe des valeurs autour d'une thématique (semi-conducteurs, énergie…). Elle ne
contient **pas** de transactions : ses chiffres sont ceux du portefeuille, limités à ses
valeurs. Une valeur peut appartenir à plusieurs poches, et une poche peut contenir des valeurs
**non détenues**, simplement suivies.

| Quoi | Où |
|---|---|
| Page | `frontend/src/routes/Pockets.svelte` (`#/poches`) |
| Modale Nouvelle / Modifier | `frontend/src/lib/components/PocketModal.svelte` |
| Liste des périodes (partagée avec la Vue d'ensemble) | `frontend/src/lib/components/PeriodPicker.svelte` |
| Tableau des valeurs (lignes suivies comprises ; le nom ouvre la fiche Analyse) | `frontend/src/lib/components/PositionsTable.svelte` |
| Fonctions pures (libellés des cartes, choix de la modale) | `frontend/src/lib/pockets.ts`, testées dans `pockets.test.ts` |
| Composition et chiffres | `backend/stock_screener/pockets/service.py` |
| Routes | `backend/stock_screener/api/pockets.py` |
| Tests | `tests/test_pockets.py` |

---

## 1. Règles (choix validés)

| Règle | Détail |
|---|---|
| Nom | Obligatoire, 60 caractères au plus, espaces normalisés, **unique sans tenir compte des majuscules** (« IA » et « ia » : refusé) |
| Valeurs | Au moins une ; chacune doit avoir une cotation de référence (sinon pas de cours à suivre) |
| Multi-appartenance | Une valeur dans deux poches compte **entière** dans les deux |
| Valeur non détenue | Suivie : cours, variation du jour, mini-courbe. N'entre ni dans la valeur, ni dans la performance, ni dans les poids |
| Valeur vendue entièrement | Reste dans la poche, affichée « Vendue · non détenue ». Sa plus-value réalisée compte dans la poche, et la courbe garde son historique |
| Ordre des cartes | Ordre de création (`pocket.sort_order`) ; réordonner viendra plus tard |
| Suppression | Supprime la poche et ses appartenances ; **les transactions ne sont pas touchées** |
| Cours | Une valeur ajoutée à une poche est suivie par le rafraîchissement des cours (`tracked_instrument_ids`), qui est relancé aussitôt |

---

## 2. Mise en page

```text
Mes poches   Variation sur 1 mois
┌ Semi-conducteurs ─┐ ┌ Industrie & aéro ─┐ ┌ Santé & optique ─┐ ┌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌┐
│ 3 valeurs · 1 suivie│ 2 valeurs · 1 suivie│ 2 valeurs         │ ╎ + Nouvelle poche ╎
│ −1,88 %      ╱╲╱  │ │ +1,51 %     ╱╲╱  │ │ −1,97 %    ╱╲╱  │ └╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌╌┘
└───────────────────┘ └──────────────────┘ └─────────────────┘
┌ THÉMATIQUE ─────────────────────────────────────────────────────────────────┐
│ Semi-conducteurs   [✎ Modifier la poche]                       [en % | en €] │
│ Valeur de la poche · Plus-value latente · Plus-value réalisée ·              │
│ Variation · 1 mois · Poids dans le portefeuille                              │
│ Jour … 5 ans │ courbe de performance de la poche                             │
└─────────────────────────────────────────────────────────────────────────────┘
┌ Valeurs de la poche · 3 valeurs                         Tendance [Jour|Mois] ┐
│ ASML      93,9 % de la poche     7   500,00 €   1 235,00 €   8 645 € …        │
│ NVIDIA    Suivie · non détenue   —   —          138,81 $US   —       …  ╱╲╱  │
└─────────────────────────────────────────────────────────────────────────────┘
```

- **Carte** : nom, nombre de valeurs (et combien sont suivies), variation sur la période
  choisie (en % ou en € selon la bascule), mini-courbe de la performance cumulée. La carte
  affichée a une bordure accent. « — » et pas de courbe si la poche n'a rien détenu sur la
  période.
- **Synthèse** : les KPI de la poche (§ 3) et sa courbe, avec la liste des 8 périodes.
- **Valeurs de la poche** : d'abord les positions détenues (le même tableau que la Vue
  d'ensemble, poids « de la poche »), puis les valeurs non détenues, grisées, par nom : cours,
  variation du jour (en % ; « — » en mode €, faute de quantité) et mini-courbe.
- **Aucune poche** : un texte d'explication sous la carte « Nouvelle poche ».

---

## 3. Chiffres

Tous calculés par le backend, avec les fonctions du portefeuille limitées aux valeurs de la
poche (`instrument_ids`, voir [calculs.md](calculs.md)) : aucun calcul nouveau.

| KPI | Calcul |
|---|---|
| Valeur de la poche | Somme des positions détenues de la poche (une valeur sans cours : son coût) |
| Plus-value latente | Idem portefeuille, sur ces positions ; en € et en % |
| Plus-value réalisée | Cumul des ventes des valeurs de la poche, positions soldées comprises |
| Variation · période | Courbe de la poche : TWR en %, gain cumulé en € (achats et ventes neutralisés) |
| Poids dans le portefeuille | Valeur de la poche ÷ valeur du portefeuille. Avec la multi-appartenance, la somme des poids des poches peut dépasser 100 % |
| Poids d'une ligne | Valeur de la ligne ÷ valeur de la poche |

La variation d'une carte et celle de la synthèse sont la même courbe : elles sont toujours
égales. La mini-courbe d'une carte est cette courbe réduite à 60 points au plus (premier et
dernier gardés).

---

## 4. Modale « Nouvelle poche » / « Modifier la poche »

- **Nom de la poche**.
- **Valeurs** : cases à cocher, les positions détenues d'abord, puis les valeurs suivies de la
  poche, chacune triée par nom (accents ignorés).
- **Ajouter une autre valeur (à suivre)** : la recherche de la saisie manuelle (base locale,
  puis Yahoo). La valeur choisie s'ajoute à la liste, cochée.
- **Créer la poche / Enregistrer** grisé sans nom ou sans valeur ; les refus du serveur (nom
  déjà pris…) s'affichent dans la modale.
- **Supprimer** (modification seulement), après confirmation.

**Saisie manuelle** : la modale « Importer manuellement une valeur » propose aussi les poches
existantes (cases « Poches », facultatif). La valeur saisie rejoint les poches cochées.

---

## 5. Préférences et fraîcheur

- **Période, unité et tendance Jour / Mois sont partagées** avec la Vue d'ensemble (même
  `localStorage`, clé `overview-prefs`) : choisir « 3 mois » ici le choisit là-bas.
- La **poche affichée** est mémorisée (`pocketId`) ; si elle a été supprimée, la première
  poche est affichée.
- Comme la Vue d'ensemble, l'écran recharge tout quand l'heure des derniers cours change
  (`serverStatus`), et après chaque création, modification ou suppression.

---

## 6. Routes HTTP (`api/pockets.py`)

| Route | Contenu |
|---|---|
| `GET /api/pockets?period=1M` | Une carte par poche : `id`, `name`, `instrument_ids`, `count`, `held`, `value_eur`, `gain_eur`, `return_pct` (null sans historique), `spark` |
| `GET /api/pocket-names` | `[{id, name}]`, sans calcul (saisie manuelle) |
| `POST /api/pockets` | `{name, instrument_ids}` → 201 `{id, name, instrument_ids}` ; 422 avec un message lisible si refusé |
| `GET /api/pockets/{id}` | Détail : `summary` (comme `GET /api/portfolio`), `portfolio_weight`, `positions` (poids relatifs à la poche), `watch` (non détenues : `price`, `currency`, `day_change_pct`, `stale`, `sold`…) ; 404 si inconnue |
| `PUT /api/pockets/{id}` | Nouveau nom et nouvelle composition (remplace l'ancienne) |
| `POST /api/pockets/{id}/members` | `{instrument_id}` : ajoute une valeur, sans effet si elle y est déjà (204) |
| `DELETE /api/pockets/{id}` | 204 ; les transactions restent |
| `GET /api/portfolio/sparklines?range=&instrument_ids=` | Mini-courbes de ces valeurs, détenues ou non |

La création, la modification et l'ajout relancent le rafraîchissement des cours, pour qu'une
valeur suivie nouvelle ait ses cours dans la minute.

---

## 7. Tests

| Quoi | Comment |
|---|---|
| Nom (doublon sans majuscules, vide, trop long), valeur inconnue ou sans cotation | `tests/test_pockets.py` |
| Modification de la composition, ajout idempotent, suppression sans toucher aux transactions | idem |
| Valeur suivie hors totaux, poids dans la poche et le portefeuille, valeur dans deux poches, valeur vendue (réalisé, courbe) | idem |
| Cartes (variation = courbe de la poche, poche sans historique), réduction à 60 points | idem |
| Routes (codes 201, 204, 404, 422) | idem |
| Libellés des cartes, ordre de la modale, poche mémorisée | Vitest, `src/lib/pockets.test.ts` |

---

## 8. Limites connues

- **Ordre des cartes** : création seulement, pas de glisser-déposer.
- **Valeurs suivies en mode €** : pas de variation en € (aucune quantité détenue).
- **Courbe d'une poche** : elle reflète les valeurs qui sont dans la poche **aujourd'hui**, sur
  tout leur historique (une valeur ajoutée hier apporte toute sa performance passée).
