# Analyse d'une action

L'écran Analyse (`#/analyse`) montre une valeur à la fois, détenue ou non. À gauche, une barre
latérale pour la choisir. À droite, sa fiche. La valeur ouverte est dans l'URL
(`#/analyse/42`, 42 = `instrument.id`) : le retour arrière et les liens des autres écrans
fonctionnent sans état caché.

| Quoi | Où |
|---|---|
| Page | `frontend/src/routes/Analysis.svelte` (`#/analyse`, `#/analyse/<id>`) |
| Barre latérale | `frontend/src/lib/components/AnalysisSidebar.svelte` |
| Recherche (partagée avec la saisie manuelle) | `frontend/src/lib/search.svelte.ts` |
| Fonctions pures (identifiant dans l'URL, clavier) | `frontend/src/lib/analysis.ts`, testées dans `analysis.test.ts` |
| Paramètre de route (`/analyse/42`) | `frontend/src/lib/router.svelte.ts` (`router.param`) |
| Barre latérale, consultations | `backend/stock_screener/analysis/service.py` |
| Routes | `backend/stock_screener/api/analysis.py`, `GET /instruments/{id}` dans `api/instruments.py` |
| Table | `recent_view` (migration `0005_recent_view.sql`) |
| Tests | `tests/test_analysis.py` |

**Avancement de la phase 4** : la barre latérale est faite. La fiche (cours, variation du
jour, KPI) vient ensuite, puis le graphique en chandeliers, les moyennes mobiles et les outils
de tracé. Pour l'instant, la fiche affiche le nom, le ticker, la place, la devise et l'ISIN.

---

## 1. Mise en page

```text
┌ Barre latérale (300 px) ──────┐ ┌ Fiche ─────────────────────────────────────┐
│ 🔍 Nom, ticker ou ISIN        │ │ ESSILORLUXOTTICA                           │
│                               │ │ EL · Euronext Paris · EUR · FR0000121667   │
│ MON PORTEFEUILLE              │ │                                            │
│ [EL]  EssilorLuxottica 171,70 │ │   (cours, KPI, graphique : étapes à venir) │
│       EL.PA           +1,20 % │ │                                            │
│ [ASML] ASML Holding    …      │ │                                            │
│                               │ │                                            │
│ CONSULTÉES RÉCEMMENT  Effacer │ │                                            │
│ [NVDA] NVIDIA        181,20 $ │ │                                            │
│        NVDA          −0,85 %  │ │                                            │
└───────────────────────────────┘ └────────────────────────────────────────────┘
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
| Quand | Chaque ouverture d'une fiche (barre latérale, lien d'un tableau, URL), après avoir vérifié que la valeur existe |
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
    P->>API: GET /instruments/42
    API-->>P: nom, ticker, place, devise, ISIN
    P->>API: POST /analysis/recent {instrument_id: 42}
    P->>API: GET /analysis/sidebar
    API-->>P: portfolio[], recent[] (42 en tête)
```

> Une valeur ni détenue ni dans une poche **n'a pas encore de cours** : elle n'est pas suivie
> par le rafraîchissement (voir [cours.md](cours.md)). Le chargement de ses cours à
> l'ouverture de la fiche arrive avec l'étape suivante. D'ici là, elle affiche « — ».

---

## 5. Rafraîchissement

| Événement | Effet |
|---|---|
| Ouverture d'une fiche | Recharge la barre latérale (la valeur passe en tête des récentes) |
| Nouveaux cours (`quotes_as_of` change, toutes les 5 min en séance) | Recharge la barre latérale : cours et variations |
| Changement de valeur | Ne remonte pas en haut de la page (seul un changement d'écran le fait) |

---

## 6. Liens depuis les autres écrans

Dans les tableaux de la Vue d'ensemble et des Poches, le **nom de la valeur** est un lien vers
sa fiche (`#/analyse/<id>`), pour les lignes détenues comme pour les valeurs suivies.

---

## 7. API

| Méthode | Route | Rôle |
|---|---|---|
| `GET` | `/api/analysis/sidebar` | `{portfolio: [...], recent: [...]}` : lignes avec `instrument_id`, `name`, `ticker`, `currency`, `price`, `day_change_pct` (ratio), `stale`, `held` |
| `POST` | `/api/analysis/recent` | Corps `{instrument_id}` : note la consultation. 204, ou 404 si la valeur est inconnue |
| `DELETE` | `/api/analysis/recent` | Vide la liste (204) |
| `GET` | `/api/instruments/{id}` | Une valeur du référentiel avec sa cotation de référence (404 si inconnue) |
