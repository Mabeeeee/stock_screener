# Analyse d'une action

L'écran Analyse (`#/analyse`) montre une valeur à la fois, détenue ou non. À gauche, une barre
latérale pour la choisir. À droite, sa fiche. La valeur ouverte est dans l'URL
(`#/analyse/42`, 42 = `instrument.id`) : le retour arrière et les liens des autres écrans
fonctionnent sans état caché.

| Quoi | Où |
|---|---|
| Page | `frontend/src/routes/Analysis.svelte` (`#/analyse`, `#/analyse/<id>`) |
| Barre latérale | `frontend/src/lib/components/AnalysisSidebar.svelte` |
| Fiche (en-tête, indicateurs, ma position) | `frontend/src/lib/components/StockSheet.svelte` |
| Carte du graphique (période, moyennes, outils) | `frontend/src/lib/components/StockChartCard.svelte` |
| Graphique en chandeliers et calque des tracés | `frontend/src/lib/components/CandleChart.svelte` |
| Préférences du graphique (période, moyennes visibles, couleurs) | `frontend/src/lib/analysis-prefs.svelte.ts` |
| Recherche (partagée avec la saisie manuelle) | `frontend/src/lib/search.svelte.ts` |
| Fonctions pures (URL, clavier, formats de la fiche, intervalle 52 semaines, temps ↔ index des barres, distance d'un tracé) | `frontend/src/lib/analysis.ts`, testées dans `analysis.test.ts` |
| Paramètre de route (`/analyse/42`) | `frontend/src/lib/router.svelte.ts` (`router.param`) |
| Barre latérale, consultations, fiche, graphique, tracés | `backend/stock_screener/analysis/service.py` |
| Indicateurs de marché (séance, 52 semaines, volume moyen) | `backend/stock_screener/domain/market.py` |
| Barres selon la période, moyennes mobiles | `backend/stock_screener/domain/chart.py` |
| Routes | `backend/stock_screener/api/analysis.py`, `GET /instruments/{id}` dans `api/instruments.py` |
| Tables | `recent_view` (migration `0005_recent_view.sql`), `drawing` (`0006_drawing.sql`) |
| Tests | `tests/test_analysis.py` (barre latérale, fiche), `tests/test_chart.py` (graphique, tracés) |

**Phase 4 terminée** : barre latérale, fiche, graphique en chandeliers avec volume, moyennes
mobiles, outils de tracé gardés par valeur, lien vers la recherche avancée.

---

## 1. Mise en page

```text
┌ Barre latérale (300 px) ──────┐ ┌ Fiche ─────────────────────────────────────┐
│ 🔍 Nom, ticker ou ISIN        │ │ [EL] ESSILORLUXOTTICA            171,70 €  │
│                               │ │ EL.PA · Euronext Paris   +2,05 € (+1,21 %) │
│ MON PORTEFEUILLE              │ │ (En portefeuille) (Santé)  Cours au 16:00  │
│ [EL]  EssilorLuxottica 171,70 │ │                                            │
│       EL.PA           +1,20 % │ │ Séance · Ouverture · Clôture veille ·      │
│ [ASML] ASML Holding    …      │ │ Volume du jour · Plus haut / bas 52 sem. · │
│                               │ │ Volume moyen 3 mois · Écart au plus haut   │
│ CONSULTÉES RÉCEMMENT  Effacer │ │ 150,20 € ━━━━━━━━━━━●━━━━ 182,40 €          │
│ [NVDA] NVIDIA        181,20 $ │ └────────────────────────────────────────────┘
│        NVDA          −0,85 %  │ ┌ Ma position (tous comptes) ────────────────┐
└───────────────────────────────┘ │ Quantité · PRU · Valeur · PV latente ·     │
                                  │ Variation du jour · Poids · PV réalisée    │
                                  └────────────────────────────────────────────┘
                                  ┌ Graphique ─────────────────────────────────┐
                                  │ Jour     MM (séances) [10][50][100][200]   │
                                  │ Semaine  [Tendance][Horizontale][Gomme]    │
                                  │ 1 mois     Tout effacer                    │
                                  │ 3 mois   lun. 7 déc. · O H B C · Vol.      │
                                  │ 6 mois   MM10 · MM50 · MM100 · MM200       │
                                  │ YTD      ┃╻┃ chandeliers + moyennes  ─ 72,26│
                                  │ 3 ans    ▂▃▅▂ volume                       │
                                  │ 5 ans                                      │
                                  └────────────────────────────────────────────┘
```

La barre latérale reste visible quand on fait défiler la fiche (`position: sticky`). Elle
défile seule si ses listes sont longues.

---

## 2. Recherche

C'est la même recherche que dans la saisie manuelle (voir
[referentiel-valeurs.md](referentiel-valeurs.md)) : sans accents, par nom (mots dans
n'importe quel ordre), ticker ou ISIN. La logique est dans `InstrumentSearch`
(`search.svelte.ts`), utilisée par `ValuePicker` et par la barre latérale.

| Étape | Comportement |
|---|---|
| Frappe (2 caractères ou plus) | Référentiel local, 200 ms après la dernière touche, 8 résultats au plus |
| Réponses dans le désordre | Une réponse lente n'écrase pas celle d'une frappe plus récente |
| « Chercher … sur Internet » | Recherche Yahoo, pour une valeur absente du référentiel |
| Choix d'un résultat Yahoo | La valeur est ajoutée au référentiel, puis sa fiche s'ouvre |

**Clavier** (champ en `role="combobox"`) :

| Touche | Effet |
|---|---|
| ↓ / ↑ | Parcourt les résultats ; après le dernier, revient au champ |
| Entrée | Ouvre le résultat surligné, sinon le premier. Sans résultat, lance la recherche Yahoo |
| Échap | Vide le champ |

---

## 3. Mon portefeuille

Les positions ouvertes (tous comptes), dans l'ordre de la Vue d'ensemble : **par valeur
décroissante**. Chaque ligne affiche :

| Élément | Source |
|---|---|
| Pastille, nom, ticker | Référentiel (cotation de référence) |
| Cours | Dernier cours en cache, **en devise de cotation** (jamais converti) |
| Variation du jour | `change_pct` du dernier cours, en devise de cotation : c'est la variation de l'action, pas celle de la position en euros |
| Point orange | Cours en retard (place en séance, dernier cours de plus de 40 min) |

Une valeur sans ticker ou jamais synchronisée affiche « — ».

---

## 4. Consultées récemment

**Choix validé** : la liste est gardée **dans la base SQLite** (table `recent_view`), pas
dans le navigateur. Elle survit à un changement de navigateur et à l'application empaquetée
(phase 6).

| Règle | Détail |
|---|---|
| Quand | Chaque ouverture d'une fiche (barre latérale, lien d'un tableau, URL), avant de charger la fiche ; 404 si la valeur n'existe pas |
| Doublons | Aucun : une ligne par valeur, rouvrir met à jour `viewed_at` et la remonte en tête |
| Ordre | De la plus récente à la plus ancienne |
| Taille | **12 valeurs** (`RECENT_LIMIT`) ; les plus anciennes sont supprimées au-delà |
| Valeurs détenues | Elles y figurent aussi (c'est un historique de consultation) |
| Effacer | Le lien « Effacer » vide la liste (`DELETE /analysis/recent`) |
| Valeur supprimée du référentiel | Sa ligne part avec elle (`ON DELETE CASCADE`) |

```mermaid
sequenceDiagram
    participant U as Barre latérale / tableau
    participant P as Analysis.svelte
    participant API as API
    U->>P: #/analyse/42
    P->>API: POST /analysis/recent {instrument_id: 42}
    P->>API: GET /analysis/instruments/42
    API-->>P: fiche (voir §5)
    P->>API: GET /analysis/sidebar
    API-->>P: portfolio[], recent[] (42 en tête)
```

Une valeur consultée devient **suivie** par le rafraîchissement des cours, comme les valeurs
détenues ou en poche (voir [cours.md](cours.md)) : la liste des récentes a donc toujours des
cours à jour. C'est au plus 12 valeurs de plus à synchroniser.

---

## 5. La fiche

Tous les cours sont **dans la devise de cotation** (jamais convertis) ; seule « Ma position »
est en euros.

### En-tête

| Élément | Détail |
|---|---|
| Pastille, nom | Comme dans les tableaux |
| Ligne d'identité | Ticker · place · devise · ISIN (ce qui est connu), et le lien **Recherche avancée** (`#/recherche/<id>`, voir §8) |
| Étiquettes | « ETF », « En portefeuille », et une étiquette par poche contenant la valeur : un clic ouvre la poche |
| Cours | Dernier cours (même calcul que partout, voir [cours.md](cours.md) §10) |
| Variation du jour | En devise et en %, par rapport à la clôture de la séance précédente |
| Cours au … | Heure de Paris ; date seule si le cours ne vient que du quotidien. « en retard » en orange si la place est en séance et le cours a plus de 40 min |

### Indicateurs de marché

Calculés dans `domain/market.py` à partir du cache (barres quotidiennes sur 52 semaines,
barres 5 min des 4 derniers jours).

| Indicateur | Règle |
|---|---|
| Séance | Plus bas – plus haut de la séance du dernier cours. Barre quotidienne, sinon barres 5 min de la séance (lundi matin, avant que Yahoo crée la barre du jour) |
| Ouverture, volume du jour | Même source que la séance |
| Clôture veille | Clôture de la séance précédente (référence de la variation) |
| Plus haut / plus bas 52 sem. | **Choix validé** : sur 52 semaines (364 jours), mèches comprises (`high` / `low` des barres quotidiennes), séance en cours comprise, avec la date |
| Volume moyen 3 mois | **Choix validé** : moyenne des volumes quotidiens sur les 3 derniers mois calendaires (borné en fin de mois : 31 mai → 28 février), séance en cours comprise, comme les sites de bourse. Les séances sans volume sont ignorées ; le nombre de séances retenues est affiché |
| Écart au plus haut | Cours ÷ plus haut 52 semaines − 1 (négatif ou nul) |
| Intervalle 52 semaines | Barre du plus bas au plus haut, avec un point à la place du cours |

Volumes en nombre de titres, abrégés : « 845 », « 12,3 k », « 1,2 M ».

### Ma position

Affichée si la valeur est détenue, ou si elle a été vendue avec une plus-value réalisée
(« soldée »). Les chiffres sont ceux de la Vue d'ensemble pour cette ligne (voir
[calculs.md](calculs.md)) : quantité et PRU (tous comptes), valeur, plus-value latente,
variation du jour en euros, poids dans le portefeuille, plus-value réalisée sur la valeur.
Un historique incomplet (plus de titres vendus que détenus) est signalé.

### Cours à la demande

```mermaid
sequenceDiagram
    participant P as Analysis.svelte
    participant API as API
    participant R as Rafraîchissement
    participant Y as Yahoo
    P->>API: POST /analysis/recent {42}
    API->>R: wake()
    P->>API: GET /analysis/instruments/42
    API-->>P: quote: null (pas encore de cours)
    R->>Y: 5 ans en quotidien, 7 jours en 5 min
    loop toutes les 2 s, 40 s au plus
        P->>API: GET /analysis/instruments/42
    end
    API-->>P: quote, séance, 52 semaines, volume moyen
```

| Cas | Affichage |
|---|---|
| Cours en cours de chargement | « Chargement des cours… » (2 à 3 s en pratique) |
| Pas de ticker | « Pas de ticker : aucun cours à charger. » |
| Yahoo n'a rien renvoyé | « Aucun cours disponible », avec le message d'erreur de la dernière synchronisation (`price_error`) |
| Toujours rien après 40 s | « Aucun cours disponible » ; le rafraîchissement ne réessaie pas avant le prochain lancement (voir [cours.md](cours.md) §9) |

---

## 6. Graphique

Lightweight Charts (comme la courbe de la Vue d'ensemble), axe du temps à l'heure de Paris,
**sans défilement ni zoom** : la période se choisit à gauche (8 périodes, liste partagée avec
la Vue d'ensemble). Période et moyennes visibles sont mémorisées (`localStorage`,
`analysis-prefs`) et valent pour toutes les valeurs.

### Barres selon la période

`domain/chart.py`, à partir du cache des cours (voir [cours.md](cours.md)) :

| Période | Barres | Source |
|---|---|---|
| Jour | 5 min | Barres 5 min de la dernière séance en cache |
| Semaine | 30 min | Barres 5 min des 7 derniers jours, regroupées par tranches de 30 min (ouverture de la première, plus haut / bas, clôture de la dernière, volumes additionnés) |
| 1 mois, 3 mois, 6 mois, YTD | Quotidiennes | Depuis le premier jour de la période (même règle que la Vue d'ensemble) |
| 3 ans, 5 ans | Hebdomadaires | Calculées à partir du quotidien (lundi → dimanche), semaine du premier jour comprise |

Sans 5 min en cache (valeur tout juste chargée hors séance…), Jour et Semaine montrent les
10 dernières séances en quotidien.

**Rendu** : chandeliers verts (hausse) / orange (baisse), mêmes couleurs que le reste de
l'application ; volume en histogramme dans le bas du graphique (20 % de la hauteur, sa propre
échelle, couleur de la bougie atténuée). Le dernier cours est rappelé sur l'axe de droite.

**Légende** (en haut à gauche) : la barre survolée, sinon la dernière : date (ou date et
heure), ouverture / plus haut / plus bas / clôture, variation par rapport à la clôture de la
barre précédente, volume, et la valeur des moyennes mobiles visibles.

### Moyennes mobiles

| Règle | Détail |
|---|---|
| Lesquelles | Moyennes **simples** sur 10, 50, 100 et 200 clôtures |
| Quand | **À partir de 3 mois** (3 mois, 6 mois, YTD, 3 ans, 5 ans). Les boutons sont grisés sur Jour, Semaine et 1 mois |
| Unité | En **séances** sur 3 mois, 6 mois et YTD ; en **semaines** sur 3 et 5 ans (« MM (séances) » / « MM (semaines) » dans la barre d'outils) |
| Calcul | Sur **tout l'historique en cache**, puis coupé à la période : la MM200 est juste dès la première barre affichée si le cache remonte assez loin |
| Limite | Le quotidien remonte à 5 ans (ou à la première transaction) : en hebdo, la MM200 (≈ 4 ans) n'apparaît qu'en cours de période, la MM100 sur 5 ans aussi |
| Affichage | Chaque moyenne s'affiche ou se masque d'un clic ; trait de 2 px, sans étiquette sur l'axe |

**Couleurs** (identité de chaque moyenne, toujours dans le même ordre) : MM10 `#e24d8b`
(magenta), MM50 `#2457f5` (bleu accent), MM100 `#00a0b8` (cyan), MM200 `#6a4ce2` (violet).
Elles ont été **vérifiées au validateur de palette** (écart pour les daltonismes, écart en
vision normale, contraste ≥ 3:1 sur fond blanc) et s'écartent du vert et de l'orange des
chandeliers. Une couleur n'est jamais seule : chaque bouton et chaque valeur de la légende
porte son nombre (« MM50 »).

### Tracés

Trois outils, et « Tout effacer ». Les tracés sont **gardés en base, par valeur** (table
`drawing`) : ils réapparaissent à la réouverture de la fiche, sur toutes les périodes.

| Outil | Utilisation |
|---|---|
| Tendance | Clic sur un premier point, puis sur un second (aperçu en pointillés entre les deux). Échap ou un autre outil annule. Le segment relie les deux points, sans prolongement |
| Horizontale | Clic au prix voulu (ligne d'aide en pointillés). Ligne sur toute la largeur, prix rappelé sur l'axe de droite |
| Gomme | Le tracé survolé (à moins de 8 px) passe en orange ; un clic le supprime |
| Tout effacer | Demande confirmation (« Effacer 3 tracés ? Oui / Non »), puis supprime tous les tracés de la valeur |

Après un tracé, l'outil se désactive (un tracé par clic d'outil). Une phrase d'aide sous la
barre d'outils rappelle le geste ; sa place est réservée pour que le graphique ne bouge pas
quand on choisit un outil.

**Coordonnées** : un tracé est enregistré en **instants** (secondes UTC) et en **prix** (devise
de cotation), jamais en pixels ni en numéros de barre. Une barre quotidienne ou hebdomadaire
est à minuit UTC de sa date, comme dans `price_bar`. Pour dessiner, chaque instant est placé
parmi les barres affichées (`timeToLogical`) :

- entre deux barres : interpolation (un vendredi tombe dans la barre hebdomadaire de sa
  semaine) ;
- avant la première ou après la dernière barre : prolongement à l'espacement des barres du
  bord (le tracé sort de l'écran) ;
- l'index obtenu (fractionnaire) est converti en abscisse en interpolant entre les deux barres
  entières voisines : `logicalToCoordinate` de Lightweight Charts n'accepte que des index
  entiers.

Un tracé fait en quotidien se retrouve donc au même endroit en hebdomadaire ou en 30 min.

**Rendu** : les lignes horizontales sont des lignes de prix de la série (étiquette sur l'axe,
gérées par Lightweight Charts). Les lignes de tendance sont dessinées dans un **calque SVG**
posé sur le graphique et recalculé quand l'échelle change (données, taille de la fenêtre), deux
images après le changement (Lightweight Charts redessine à l'image suivante). Le calque ne
reçoit la souris que lorsqu'un outil est actif : sinon, le survol du graphique (réticule,
légende) fonctionne normalement.

```mermaid
sequenceDiagram
    participant U as Utilisateur
    participant C as CandleChart (calque SVG)
    participant API as API
    U->>C: Tendance, clic 1 (x, y)
    C->>C: x → index → instant ; y → prix
    U->>C: clic 2
    C->>API: POST /analysis/instruments/42/drawings {TREND, t1, p1, t2, p2}
    API-->>C: tracé (id)
    Note over C: redessiné à chaque période :<br/>instant → index → abscisse
```

---

## 7. Rafraîchissement

| Événement | Effet |
|---|---|
| Ouverture d'une fiche | Note la consultation, réveille le rafraîchissement, charge la fiche puis la barre latérale (la valeur passe en tête des récentes) |
| Arrivée des premiers cours d'une valeur | Recharge aussi le graphique et la barre latérale |
| Nouveaux cours (`quotes_as_of` change, toutes les 5 min en séance) | Recharge la fiche, le graphique et la barre latérale |
| Changement de valeur | Ne remonte pas en haut de la page (seul un changement d'écran le fait) |

---

## 8. Liens avec les autres écrans

Dans les tableaux de la Vue d'ensemble et des Poches, le **nom de la valeur** est un lien vers
sa fiche (`#/analyse/<id>`), pour les lignes détenues comme pour les valeurs suivies.

Depuis la fiche, **Recherche avancée** ouvre `#/recherche/<id>` : santé financière de la
valeur, avec un lien de retour vers sa fiche (voir [recherche.md](recherche.md)).

---

## 9. API

| Méthode | Route | Rôle |
|---|---|---|
| `GET` | `/api/analysis/sidebar` | `{portfolio: [...], recent: [...]}` : lignes avec `instrument_id`, `name`, `ticker`, `currency`, `price`, `day_change_pct` (ratio), `stale`, `held` |
| `POST` | `/api/analysis/recent` | Corps `{instrument_id}` : note la consultation et réveille le rafraîchissement. 204, ou 404 si la valeur est inconnue |
| `GET` | `/api/analysis/instruments/{id}` | `{sheet, price_error}`. `sheet` : identité, `tracked`, `quote` (`price`, `previous_close`, `change`, `change_pct`, `as_of`, `session`, `stale`), `session` (`day`, `open`, `high`, `low`, `volume`), `high_52w` / `low_52w` (`price`, `day`), `avg_volume_3m`, `volume_sessions`, `position` (montants exacts en texte) ou `null`, `realized_eur`, `pockets`. 404 si la valeur est inconnue |
| `DELETE` | `/api/analysis/recent` | Vide la liste (204) |
| `GET` | `/api/analysis/instruments/{id}/chart?period=1D\|1W\|1M\|3M\|6M\|YTD\|3Y\|5Y` | `interval` (`5m`, `30m`, `1d`, `1wk`), `currency`, `bars` (format de Lightweight Charts : `time` en secondes UTC pour 5 et 30 min, `YYYY-MM-DD` sinon ; `open`, `high`, `low`, `close`, `volume`), `averages` (`length`, `points` sans les premières barres où la moyenne n'existe pas), `ma_unit` (`day`, `week` ou `null`). Période par défaut : 6 mois. 404 si la valeur est inconnue, 422 sur une période inconnue |
| `GET` | `/api/analysis/instruments/{id}/drawings` | Tracés de la valeur, dans l'ordre de création : `id`, `kind` (`TREND` ou `HLINE`), `t1`, `p1`, `t2`, `p2` |
| `POST` | `/api/analysis/instruments/{id}/drawings` | Corps : `{kind, p1, t1, t2, p2}` (seulement `p1` pour `HLINE`). 201. 422 si un prix n'est pas positif, s'il manque un instant ou si les deux instants sont égaux. Les points d'une tendance sont remis de gauche à droite |
| `DELETE` | `/api/analysis/instruments/{id}/drawings` | Efface tous les tracés de la valeur (204) |
| `DELETE` | `/api/analysis/drawings/{drawing_id}` | Efface un tracé (204, 404 s'il n'existe pas) |
| `GET` | `/api/instruments/{id}` | Une valeur du référentiel avec sa cotation de référence (404 si inconnue) |
