# Vue d'ensemble

L'écran d'accueil : synthèse du portefeuille, courbe de performance sur 8 périodes, tableau des
positions avec mini-courbes, journal des transactions. Il suit la maquette de référence (lien
dans le README) et n'affiche que des chiffres calculés par le backend : aucun calcul financier
n'est fait dans le navigateur (voir [calculs.md](calculs.md)).

| Quoi | Où |
|---|---|
| Page | `frontend/src/routes/Overview.svelte` |
| Synthèse (KPI, bascule % / €) | `frontend/src/lib/components/SummaryCard.svelte` |
| Courbe de performance (Lightweight Charts) | `frontend/src/lib/components/PerfChart.svelte` |
| Tableau des positions | `frontend/src/lib/components/PositionsTable.svelte` |
| Mini-courbe | `frontend/src/lib/components/Sparkline.svelte` |
| Journal, saisie manuelle | `TransactionJournal.svelte`, `ManualEntryModal.svelte` (voir [import.md](import.md)) |
| Périodes, unités, heure de Paris (fonctions pures) | `frontend/src/lib/perf.ts` |
| Formats (cours en devise, montants, pastilles) | `frontend/src/lib/format.ts` |
| État des cours partagé (en-tête + Vue d'ensemble) | `frontend/src/lib/status.svelte.ts` |
| Liste des périodes | `frontend/src/lib/components/PeriodPicker.svelte` (aussi dans les Poches) |
| Préférences d'affichage (partagées avec les Poches) | `frontend/src/lib/prefs.svelte.ts` |
| Tests (Vitest) | `frontend/src/lib/*.test.ts` |

---

## 1. Mise en page

```text
┌ Synthèse ─────────────────────────────────────────────────────────────────┐
│ Valeur du portefeuille   Plus-value latente   Plus-value réalisée          │
│ 20 838,19 €              +5 897 € (+39,47 %)  +300 €                       │
│                          Variation · 1 mois : −0,23 %       [en % | en €]  │
│ 2 valeurs sans cours (comptées à leur coût) · 1 cours en retard   (si besoin) │
└───────────────────────────────────────────────────────────────────────────┘
┌ Courbe ───────────────────────────────────────────────────────────────────┐
│ Jour      │                                                   ╱╲   +6,0 % │
│ Semaine   │        ╱╲    ╱╲                          ╱╲    ╱    ╲  +3,0 %  │
│ 1 mois  ◀ │ ─ ─ ─╱─ ─╲─ ╱─ ─╲─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─╱─ ─╲ ╱─ ─ ─ ─  0,0 %  │
│ …  5 ans  │                    ╲╱                                          │
└───────────────────────────────────────────────────────────────────────────┘
┌ Positions · 6 valeurs   [Importer des avis] [Importer manuellement] Tendance [Jour|Mois] ┐
│ Action · Qté · PRU · Cours · Valeur · Perf. totale · Perf. jour · Tendance │
└───────────────────────────────────────────────────────────────────────────┘
┌ Transactions · 12                                   [Afficher le journal] ┐
└───────────────────────────────────────────────────────────────────────────┘
```

**Portefeuille vide** (aucune transaction) : un seul écran d'accueil avec les deux boutons
d'import, à la place des cartes.

---

## 2. Synthèse

| KPI | Source (API) | Remarque |
|---|---|---|
| Valeur du portefeuille | `GET /portfolio` → `summary.value_eur` | Au dernier cours ; une valeur sans cours compte pour son coût |
| Plus-value latente | `summary.unrealized_eur`, `unrealized_pct` | Toujours en € et en %, quelle que soit la bascule |
| Plus-value réalisée | `summary.realized_eur` | Cumul des ventes, positions soldées comprises |
| Variation · période | `GET /portfolio/performance?period=` → `gain_eur` ou `return_pct` | Suit la période et l'unité choisies |

Le libellé de la variation reprend la période (« 1 mois », « depuis le 1er janv. »). Pour la
période **Jour**, il dit quelle séance est affichée : « aujourd'hui » pendant la journée,
« séance du vendredi 4 déc. » le soir d'un jour férié ou le week-end.

Sous les KPI, une ligne n'apparaît que si quelque chose fausse les chiffres :
`summary.missing_prices` (valeurs sans cours, comptées à leur coût), `stale_prices` (cours en
retard, voir [cours.md](cours.md)) et `incomplete` (historique incomplet : vente de plus de titres
que détenus).

---

## 3. Courbe de performance

**Bibliothèque** : [Lightweight Charts](https://github.com/tradingview/lightweight-charts) 5
(Apache 2.0), la même que pour les chandeliers de la phase 4. Le petit logo TradingView en bas
à gauche est l'attribution demandée par la licence : il reste affiché.

**Ce qui est tracé** (choix validé) :

| Unité | Valeur tracée | Pourquoi |
|---|---|---|
| en % | `return_pct` x 100 : performance cumulée, pondérée par le temps | Ne dépend pas des sommes investies |
| en € | `gain_eur` : gain cumulé depuis le début de la période, achats et ventes neutralisés | Le vrai gain en euros |

La valeur brute du portefeuille n'est **pas** tracée : elle monterait à chaque achat. Elle
apparaît dans l'infobulle.

**Rendu** (maquette) : série `Baseline` autour de 0, ligne couleur accent, fond très léger des
deux côtés, ligne du zéro en pointillés. Le zéro reste toujours visible (`autoscaleInfoProvider`),
la dernière valeur est rappelée sur l'axe de droite. Pas de défilement ni de zoom : la période se
choisit à gauche.

**Survol** : une infobulle avec le moment (« ven. 4 déc., 15:35 » ou « ven. 4 déc. 2026 »), la
performance et le gain (« +2,15 % · +412 € ») et la valeur du portefeuille à cet instant. Le
point survolé est retrouvé par son index (`param.logical`).

**Temps à l'heure de Paris.** L'API donne des secondes UTC pour Jour et Semaine (barres de 5 et
30 min), des dates `YYYY-MM-DD` sinon. Lightweight Charts affiche le temps en UTC : les
graduations (`tickMarkFormatter`) et l'infobulle passent donc par `perf.ts`, qui formate à
l'heure de Paris (`Intl`, fuseau `Europe/Paris`, heure d'été comprise) :

| Période | Graduations |
|---|---|
| Jour | `09:00`, `10:00` … `17:00` (`timeVisible` est indispensable, sinon une date par graduation) |
| Semaine | heures, et `1 déc.`, `2 déc.` au changement de jour |
| 1 mois … YTD | `4 déc.`, mois (`mars`), `janv. 2026` en début d'année |
| 3 ans, 5 ans | mois et années (`2024`) |

Les nuits et week-ends ne laissent pas de trou : Lightweight Charts espace les points
régulièrement.

**Chargement** : une période déjà vue reste en mémoire jusqu'au prochain rechargement (§ 6) ;
on passe d'une période à l'autre sans attendre (12 à 46 ms par courbe côté serveur).

---

## 4. Tableau des positions

Positions ouvertes, triées par valeur décroissante (ordre de `GET /portfolio`).

| Colonne | Contenu |
|---|---|
| Action | Pastille (ticker court : `EL`, `ASML`, sinon initiales), nom, poids dans le portefeuille |
| Qté | Quantité détenue (tous comptes) |
| PRU | En €, frais et TTF inclus |
| Cours | Dernier cours **dans sa devise de cotation**, jamais converti : `171,70 €`, `75,50 $US`, `12,61 SEK`, `2 500,00 GBp` ; jusqu'à 4 décimales sous 10 (`0,2255 €`) |
| Valeur | En € (change inclus) |
| Perf. totale | Plus-value latente, en % ou en € selon la bascule |
| Perf. jour | Variation depuis la clôture précédente, en % ou en € |
| Tendance | Mini-courbe du cours : dernière séance (Jour) ou un mois (Mois) |

**Marqueurs** (avec une infobulle d'explication) :
- **sans cours** : pastille grise à la place du cours ; valeur grisée (comptée à son coût),
  performances « — » ;
- **cours en retard** : point orange à côté du cours, avec l'heure du dernier cours ;
- **à vérifier** : triangle orange à côté du nom, pour un historique incomplet ou une anomalie
  du journal (TTF sans achat ce jour-là…), détaillées dans l'infobulle.

Le nom de la valeur est un lien vers sa fiche dans l'Analyse (`#/analyse/<id>`, voir
[analyse.md](analyse.md)).

**Mini-courbes** : `GET /portfolio/sparklines?range=day|month` (cours en devise de cotation).
Verte si le dernier point est au-dessus du premier, orange sinon. La bascule Jour / Mois ne
recharge que les mini-courbes.

---

## 5. Journal des transactions

Sous les positions, replié par défaut (« Afficher le journal ») ; déplié, il montre les 10
dernières transactions et « Tout afficher ». Suppression et saisie : voir [import.md](import.md).

---

## 6. Fraîcheur des données

```mermaid
flowchart LR
    S["status.svelte.ts<br/>GET /status toutes les 60 s<br/>(3 s pendant une mise à jour)"] --> H["En-tête :<br/>« Cours au … », ↻"]
    S -->|"quotes_as_of a changé"| O["Vue d'ensemble :<br/>tout recharger"]
    M["Saisie, suppression"] --> O
```

- L'état du serveur est **partagé** (`serverStatus`) : l'en-tête l'affiche, la Vue d'ensemble
  recharge tout quand l'heure des derniers cours change. Pendant la séance, les chiffres
  bougent donc toutes les 5 minutes sans rien faire (voir [cours.md](cours.md)).
- Après une saisie ou une suppression : rechargement immédiat. Les cours d'une nouvelle valeur
  arrivent ensuite par le rafraîchissement, qui recharge l'écran à son tour.
- Recharger vide le cache des courbes : la période affichée est rechargée, les autres le seront
  à la demande.

**Préférences** : période, unité et tendance Jour / Mois sont gardées dans le `localStorage`
(clé `overview-prefs`) et retrouvées à la réouverture. Par défaut : 1 mois, en %, Jour. Elles
sont **partagées avec l'écran Poches** (voir [poches.md](poches.md)), qui y garde aussi la poche
affichée.

---

## 7. Tests

| Quoi | Comment |
|---|---|
| Chiffres (valeur, PRU, performances, mini-courbes) | Backend, `pytest` (voir [calculs.md](calculs.md)) |
| Heure de Paris, graduations, libellés, unités, formats de cours | Vitest : `src/lib/perf.test.ts`, `src/lib/format.test.ts` |
| Composants | `svelte-check` (types), et vérification à l'écran |

`make test` lance pytest puis Vitest ; `make test-front` lance Vitest seul.

---

## 8. Limites connues

- **Filtre par compte** : PEA et CTO sont additionnés (roadmap, « Plus tard »).
- **Tri** : par valeur seulement, pas de tri par colonne.
- **Dividendes** non comptés (pas de source) : voir [calculs.md](calculs.md).
