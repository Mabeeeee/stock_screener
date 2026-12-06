# Calculs avec les cours

Comment l'application valorise le portefeuille et mesure ses performances : valeur,
plus-value latente, poids, perf du jour et courbes sur 8 périodes. Les cours et leur cache
sont décrits dans [cours.md](cours.md), le PRU et le journal de transactions dans
[base-de-donnees.md](base-de-donnees.md) (§4).

| Quoi | Où |
|---|---|
| Disponibilité des cours, quantités à une date, valorisation | `backend/stock_screener/domain/valuation.py` |
| Périodes, points des courbes, performance | `backend/stock_screener/domain/performance.py` |
| Lecture de la base, vue d'ensemble, mini-courbes | `backend/stock_screener/portfolio/service.py` |
| Routes HTTP | `backend/stock_screener/api/portfolio.py` |
| Types du client | `frontend/src/lib/api.ts` (`Portfolio`, `Performance`…) |
| Affichage (KPI, courbe, positions) | voir [vue-ensemble.md](vue-ensemble.md) |
| Tests | `tests/test_calculs.py` (exemples calculés à la main), `tests/test_portfolio.py` |

Les fonctions de `domain/` sont **pures** : elles ne lisent pas la base, elles reçoivent des
transactions et des cours. `portfolio/service.py` fait la lecture.

**Choix validés :**

| Sujet | Choix |
|---|---|
| Performance | En €, gain avec achats et ventes neutralisés ; en %, rendement pondéré par le temps (§3) |
| Devises | Le cours reste dans la devise de cotation (jamais converti) ; PRU, valeur et performances en €, change inclus |
| Valeur sans cours | Comptée à son coût de revient (plus-value nulle) et signalée |
| Position d'ouverture saisie | Un achat au PRU, à sa date ; sans date, entre au cours du marché le jour de la saisie |
| Comptes | PEA et CTO additionnés ; une valeur sur les deux comptes = une ligne, PRU combiné |
| Dividendes | Pas encore de source : non comptés |

À faire plus tard (notés dans la roadmap) : **filtre par compte** et **source des
dividendes**.

---

## 1. Valorisation d'une position

```
cours en €     = cours ÷ diviseur ÷ taux EUR/devise     (diviseur 100 pour GBp, 1 sinon)
valeur         = quantité × cours en €
plus-value latente = valeur − coût de revient            (frais et TTF inclus)
               en % = valeur ÷ coût − 1
poids          = valeur ÷ valeur totale
```

- Le taux vient de `fx_bar` : unités de devise pour 1 € (EUR/USD = 1,08 → 1 € = 1,08 $).
- Pour une valeur en dollars, la plus-value latente inclut donc l'**effet de change** : c'est
  ton vrai gain en euros. Le cours, lui, reste affiché en dollars.
- **Sans cours** (ticker introuvable, premier chargement pas encore fait) : la position est
  comptée à son coût de revient. Sa plus-value est nulle, et elle est signalée (`has_price`,
  `missing_prices`). Les totaux ne chutent pas pour autant.
- Quantité, coût et PRU viennent du journal de transactions (`compute_positions`), **tous
  comptes additionnés** (`holdings_at`). Ils restent en `Decimal` ; les valorisations au
  cours du marché sont en `float`, arrondies seulement à l'affichage.
- La plus-value **réalisée** cumulée (positions soldées comprises) est donnée à part dans les
  totaux.

### Quel cours, à quel instant ?

Pour valoriser le portefeuille à un instant passé sans « tricher » (utiliser un cours qui
n'était pas encore connu), chaque cours a une **heure de disponibilité** :

| Cours | Disponible à |
|---|---|
| Barre 5 min | Sa fin (début + 5 min) |
| Barre quotidienne d'une séance qui a des barres 5 min | En même temps que la dernière d'entre elles, et **elle l'emporte** |
| Barre quotidienne sans barres 5 min (historique) | Fin de sa journée (minuit UTC du lendemain) |

Le cours d'une valeur à un instant est le dernier disponible à cet instant (`join_asof` de
Polars). Ce sont les mêmes règles que pour le dernier cours ([cours.md](cours.md), §10).
La barre quotidienne de la séance contient la **clôture officielle** (fixing de 17:35 à
Paris), plus juste que la dernière barre 5 min (17:25). Résultat : la valeur « maintenant »
est exactement celle du dernier cours affiché, et la courbe du jour se termine sur la
clôture officielle.

Pour les taux de change, c'est la même règle.

---

## 2. Le problème des achats et des ventes

Si tu achètes pour 1 000 € dans le mois, la valeur du portefeuille monte de 1 000 € sans que
tu aies rien gagné. Comparer la valeur de début et de fin ne mesure donc pas la performance :
il faut **neutraliser les flux** (achats, ventes, TTF).

## 3. La méthode

Pour chaque pas de temps *k* (du point *k−1* au point *k* : une barre de 5 min, 30 min, un
jour, une semaine) :

```
Entrées_k   = achats et ouvertures du pas (montant net, frais inclus) + TTF du pas
              (ouverture saisie sans date : sa valeur au cours du marché, voir plus bas)
Sorties_k   = ventes du pas (montant net encaissé)

rendement_k = (V_k + Sorties_k) / (V_{k-1} + Entrées_k) − 1
gain_k      =  V_k + Sorties_k  −  V_{k-1} − Entrées_k
```

**Ouverture saisie sans date** (`trade.date_known = 0`, voir [import.md](import.md), § 3).
Elle est enregistrée à l'instant de la saisie, et entre dans les performances **à sa valeur
de marché** à ce point (quantité × cours × change), pas à son PRU : l'écart entre ton PRU et
le cours du jour n'est pas un gain de ce jour-là. Sans cours connu, elle entre à son coût. Le
PRU et la plus-value latente, eux, utilisent bien ton PRU.

- **En €** : gain de la période = somme des gains. C'est le vrai gain, plus-values réalisées
  comprises, quels que soient tes achats et ventes.
- **En %** : les rendements sont **enchaînés** : (1 + r₁) × (1 + r₂) × … − 1. C'est le
  rendement *pondéré par le temps*, la norme pour mesurer une performance : il ne dépend pas
  du moment où tu as investi.
- Achats en **début** de pas, ventes en **fin** de pas. Ça gère les cas limites :

| Cas | Rendement du pas |
|---|---|
| Premier achat | valeur ÷ prix payé − 1 |
| Vente totale | encaissé ÷ valeur précédente − 1 |
| Aller-retour dans la journée (NEBIUS) | encaissé ÷ payé − 1 |
| Rien détenu, rien acheté | 0 |

- La **TTF** est un coût : elle entre avec le premier achat de la valeur ce jour-là (comme
  dans le PRU), sinon en début de journée.
- L'alternative plus simple, « gain ÷ montant investi » (méthode de Dietz), a été écartée :
  elle fausse le % quand on investit beaucoup en cours de période.

### Exemples (tests de `tests/test_calculs.py`)

**Achat puis hausse.** Achat de 10 titres à 100 € + 5 € de frais lundi, 110 € mardi :

| Point | Valeur | Entrées | Rendement du pas | Gain cumulé | Perf cumulée |
|---|---|---|---|---|---|
| Vendredi (référence) | 0 | | | 0 € | 0 % |
| Lundi | 1 000 € | 1 005 € | 1 000 / 1 005 − 1 = −0,50 % | −5 € | −0,50 % |
| Mardi | 1 100 € | | 1 100 / 1 000 − 1 = +10 % | +95 € | **+9,45 %** |

Les frais sont une perte, et elle apparaît.

**Vente partielle.** 10 titres, coût 1 000 €, cours 100 € ; vente de 5 titres à 120 € (595 €
nets) ; puis 130 € :

| Point | Valeur | Sorties | Rendement du pas | Gain cumulé |
|---|---|---|---|---|
| Référence | 1 000 € | | | 0 € |
| Jour de la vente | 600 € | 595 € | (600 + 595) / 1 000 − 1 = +19,5 % | +195 € |
| Lendemain | 650 € | | 650 / 600 − 1 = +8,3 % | **+245 €** |

245 € = plus-value réalisée (595 − 500) + plus-value latente (650 − 500).

**Effet de change.** 10 titres à 100 $ ; l'euro passe de 1,25 $ à 1,00 $ : valeur de 800 € à
1 000 €, **+25 %** sans que le cours bouge.

**Sur données réelles** (essai sur une base de test : 6 EL.PA de ton avis, 3 ASML achetées
en septembre dont une revendue en novembre) : le gain sur 3 mois, 6 mois, YTD, 3 ans et
5 ans est de 432,32 € = 194,27 € réalisés + 238,05 € latents, et la performance est la même
(+10,79 %) quelle que soit la granularité de la courbe.

---

## 4. Les courbes de performance

| Période | Points | Référence (premier point) |
|---|---|---|
| Jour | Chaque fin de barre 5 min de la **dernière séance** | Clôture de la séance précédente |
| Semaine | Toutes les 30 min, sur 7 jours (sans point dans le futur) | Clôture d'avant le premier jour |
| 1 mois, 3 mois, 6 mois | Chaque séance | Dernière séance avant la période |
| YTD | Chaque séance | Dernière séance de l'année précédente |
| 3 ans, 5 ans | La dernière séance de chaque semaine, **plus** chaque jour de transaction et la séance qui le précède | Dernière séance avant la période |

- Mois : calendaires (1 mois avant le 31 mars = le 28 février).
- À chaque point, les quantités sont recalculées à partir du journal (`holdings_at` à
  l'instant du point) et valorisées au dernier cours disponible (§1).
- **Hebdomadaire et flux** : un rendement pondéré par le temps n'est exact que si l'on
  valorise juste avant et juste après chaque flux. Sans les points ajoutés, un achat un mardi
  serait compté comme fait le vendredi précédent, avec la performance de la semaine. Constaté
  sur les données réelles : 12,62 % sur 3 ans contre 10,79 % sur 3 mois, puis identiques une
  fois les points ajoutés.
- **Portefeuille créé en cours de période** : la courbe commence la veille du premier achat.
- **Jour, sans barres 5 min** en cache : les deux dernières séances quotidiennes.
- **Semaine** : un ordre passé dans un créneau de 30 min est compté au début du créneau.
  L'erreur est négligeable.
- **Poche ou ligne seule** : le même calcul limité à certaines valeurs (`instrument_ids`) :
  `performance()`, mais aussi `portfolio()` (positions, totaux, plus-value réalisée ; les
  poids sont alors relatifs à ces valeurs) et `sparklines()`. Une valeur sans transaction
  vaut 0 et ne change rien. Voir [poches.md](poches.md).
- **Perf. jour d'une ligne** : un seul pas, de la clôture de la veille à maintenant, avec les
  achats et ventes de la valeur dans la journée. Une valeur achetée aujourd'hui est donc
  mesurée par rapport à son prix d'achat, pas par rapport à la clôture de la veille. Les
  gains en € des lignes s'additionnent exactement au gain du jour du portefeuille ; les %
  peuvent différer légèrement (le portefeuille enchaîne les pas de 5 min).

---

## 5. Routes HTTP (`api/portfolio.py`)

| Route | Contenu |
|---|---|
| `GET /api/portfolio` | `summary` et `positions` (ci-dessous) |
| `GET /api/portfolio/performance?period=1M` | `period`, `start_value_eur`, `end_value_eur`, `gain_eur`, `return_pct` et `points`. `period` : `1D`, `1W`, `1M`, `3M`, `6M`, `YTD`, `3Y`, `5Y` (422 sinon). `instrument_ids=1,2,3` facultatif : poche ou ligne |
| `GET /api/portfolio/sparklines?range=day\|month` | Pour les mini-courbes : `{instrument_id: [cours…]}` en devise de cotation, dernière séance (5 min) ou 1 mois (quotidien). Rien pour une valeur sans ticker. Sans filtre : les positions ouvertes ; `instrument_ids=1,2,3` : ces valeurs, détenues ou non (poche) |

**`summary`** : `value_eur`, `cost_eur`, `unrealized_eur`, `unrealized_pct` (positions cotées
seulement), `day_gain_eur`, `day_return_pct` (ceux de la courbe « Jour »), `realized_eur`,
`positions`, `missing_prices`, `stale_prices`, `incomplete`.

**`positions`** (triées par valeur décroissante) : `instrument_id`, `name`, `listing_id`,
`ticker`, `currency`, `quantity`, `pru_eur`, `cost_eur`, `price` (devise de cotation),
`price_as_of`, `stale`, `has_price`, `value_eur`, `weight`, `unrealized_eur`,
`unrealized_pct`, `day_gain_eur`, `day_return_pct`, `incomplete`, `anomalies`.

**Points d'une courbe** : `time` au format de Lightweight Charts (secondes UTC pour Jour et
Semaine, `YYYY-MM-DD` sinon), `value_eur`, `gain_eur` et `return_pct` cumulés. La bascule
% / € de l'écran se fait sans nouvel appel.

Les montants exacts (`quantity`, `pru_eur`, `cost_eur`, `realized_eur`) sont des `Decimal`
transmis **en texte** (`"1054.28"`), comme dans le reste de l'API ; les valorisations sont
des nombres.

Temps de calcul constatés sur la base de test : 12 à 46 ms par courbe, 30 ms pour la vue
d'ensemble.

---

## 6. Limites connues

- **Dividendes** non comptés (pas encore de source) : les performances sont un peu
  sous-estimées. À reprendre quand on aura une source (roadmap, « Plus tard »).
- **Pas de filtre par compte** pour l'instant : PEA et CTO sont additionnés (roadmap).
- **Position d'ouverture** : comptée comme un achat au PRU à sa date. Si la position a été
  constituée en plusieurs fois, la courbe avant cette date est approximative. Sans date, elle
  entre au cours du marché le jour de la saisie : pas de courbe avant ce jour-là.
- **Historique incomplet** (vente de plus de titres que détenus) : la position est signalée
  (`incomplete`) ; le produit de la vente compte en entier dans les sorties, ce qui peut
  gonfler la performance de ce jour-là.
- **Divisions d'actions** : cours ajustés par Yahoo, journal non ajusté (voir
  [cours.md](cours.md)) ; la valorisation d'une position concernée est fausse jusqu'à ce que
  les opérations sur titres soient gérées.
