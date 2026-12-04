# Stock Screener

Application de bureau macOS de suivi de portefeuille d'actions (Euronext Paris) :
vue d'ensemble, poches thématiques, analyse graphique et recherche fondamentale.

> Statut : en conception. Usage personnel pour l'instant, distribution à des proches à terme,
> webapp envisagée plus tard.

Maquette de référence : [Suivi de portefeuille — design](https://claude.ai/code/artifact/6d162e45-7136-45e5-8d8b-73152b0ac88f)
(4 écrans : Vue d'ensemble, Poches, Analyse, Recherche avancée).

---

## Stack technique

| Couche | Choix | Pourquoi |
|---|---|---|
| Fenêtre native | [pywebview](https://pywebview.flowrl.com/) (WKWebView) | Vraie fenêtre macOS, légère, sans Electron |
| Backend | Python 3.12+, [FastAPI](https://fastapi.tiangolo.com/) + uvicorn | Toute la logique métier en Python ; la même API servira la future webapp |
| Données | [Polars](https://pola.rs/) | Calculs de séries (performances, moyennes mobiles, rééchantillonnage hebdo) |
| Base locale | SQLite via [SQLModel](https://sqlmodel.tiangolo.com/) | Transactions, poches, cache des cours |
| Source de cours | [yfinance](https://github.com/ranaroussi/yfinance) (derrière une interface `PriceProvider`) | Gratuit pour démarrer, remplaçable par une API payante |
| Frontend | Vite + Svelte + TypeScript | Le design est en HTML/CSS : transposition directe |
| Graphiques | [Lightweight Charts](https://github.com/tradingview/lightweight-charts) (Apache 2.0) | Chandeliers, volume, moyennes mobiles ; plugins pour les tracés |
| Synthèse de texte (LLM) | Modèle local en dev (ex. Ollama) → API Claude en production | Pas de coût pendant le développement ; derrière une interface `LLMProvider` |
| Outillage | `uv`, `ruff`, `pytest`, `npm` | |
| Packaging | PyInstaller → `.app` | |

### Architecture

```
stock_screener/
├── backend/
│   └── stock_screener/
│       ├── app.py              # point d'entrée : lance uvicorn (thread) + fenêtre pywebview
│       ├── api/                # routes FastAPI (portfolio, pockets, instruments, quotes…)
│       ├── domain/             # PRU, performances, indicateurs — Python pur, testé
│       ├── providers/          # PriceProvider (interface) + YFinanceProvider
│       ├── importers/          # import CSV Fortuneo
│       └── db/                 # modèles SQLModel, migrations, cache
├── frontend/                   # Vite + Svelte + TS (build → servi par FastAPI)
│   └── src/
│       ├── lib/                # composants : KpiCard, SegmentedControl, PerfChart, Sparkline…
│       └── routes/             # overview, pockets, analysis, research
└── tests/
```

- En dev : `vite dev` (hot reload) + FastAPI ; pywebview pointe sur le serveur Vite.
- En prod : le frontend est buildé en statique et servi par FastAPI sur `127.0.0.1`.
- Données utilisateur : `~/Library/Application Support/StockScreener/`.

### Principes

- **Le portefeuille est un journal de transactions**, pas une liste de positions figées :
  quantités et PRU en sont dérivés.
- **Aucun appel réseau depuis le frontend** : tout passe par l'API locale (cache, quotas).
- **Les sources de données sont interchangeables** (`PriceProvider`, futurs `FundamentalsProvider`,
  `NewsProvider`, `LLMProvider`).
- Données yfinance : non officielles, différées d'environ 15 min, susceptibles de casser.
  Le cache SQLite permet de continuer à fonctionner hors ligne.

---

## Roadmap

### Phase 0 — Fondations
- [x] Projet Python avec `uv` (`pyproject.toml`, ruff, pytest)
- [x] Projet frontend Vite + Svelte + TS
- [x] `app.py` : FastAPI dans un thread + fenêtre pywebview (dev et prod)
- [x] Design tokens (Inter, accent `#2457F5`, hausse `#0B7A4B`, baisse `#B54708`, gris, rayons)
- [x] Shell de l'app : barre de navigation (Vue d'ensemble / Poches / Analyse / Recherche avancée),
      horodatage « Cours au … »
- [x] Composants de base : `SegmentedControl`, `Kpi`, `Card`, `Sparkline`, `Button`, tableau, modale
      (catalogue visible sur `#/composants`)

### Phase 1 — Données et portefeuille
- [ ] Schéma SQLite : instruments, transactions, poches, appartenances, cache de cours
- [ ] `PriceProvider` + implémentation yfinance (tickers `.PA`), intraday 5 min, quotidien, hebdo
- [ ] Cache des cours et rafraîchissement (au lancement + périodique pendant la séance)
- [ ] Calculs du domaine : quantité, PRU, valeur, plus-value latente, perf. jour/période, poids
- [ ] Saisie manuelle des transactions (achat, vente, frais)
- [ ] **TODO (moi)** : fournir des exports Fortuneo réels (montants anonymisés si besoin) —
      portefeuille et historique des opérations
- [ ] Import CSV Fortuneo, écrit à partir de ces exports
- [ ] Tests unitaires des calculs

### Phase 2 — Vue d'ensemble
- [ ] KPI : valeur du portefeuille, plus-value latente (€ et %), variation sur la période
- [ ] Graphique de performance, 8 périodes (Jour, Semaine, 1 mois, 3 mois, 6 mois, YTD, 3 ans, 5 ans)
- [ ] Bascule % / €
- [ ] Tableau des positions (Qté, PRU, Cours, Valeur, Perf. totale, Perf. jour, poids) trié par valeur
- [ ] Sparklines de tendance (jour / mois)

### Phase 3 — Poches
- [ ] Cartes des poches avec variation sur la période et sparkline
- [ ] Détail d'une poche : KPI (dont poids dans le portefeuille), graphique, tableau des valeurs
- [ ] Modale de création/modification : nom + sélection des valeurs (multi-appartenance)
- [ ] Suppression d'une poche

### Phase 4 — Analyse d'une action
- [ ] Barre latérale : recherche (insensible aux accents), Mon portefeuille, Consultées récemment
- [ ] Fiche : cours, variation du jour, KPI (PRU, perf. totale, plus haut/bas, volume moyen…)
- [ ] Graphique en chandeliers + volume
- [ ] Moyennes mobiles 10/50/100/200 (à partir de 3 mois ; en semaines sur 3 et 5 ans)
- [ ] Outils de tracé : ligne de tendance, ligne horizontale, effacer — persistés par action
- [ ] Lien vers la recherche avancée

### Phase 5 — Recherche avancée
- [ ] Santé financière : CA, EBITDA, résultat net, dette nette, free cash-flow sur plusieurs années
- [ ] Indicateurs dérivés : marge EBITDA, dette nette / EBITDA, croissance annuelle moyenne du CA
- [ ] Graphique d'évolution par indicateur
- [ ] Annonces : collecte (AMF / info-financiere.fr, communiqués, flux RSS presse), filtres
      (Tout / Résultats / Communiqués / Presse)
- [ ] Interface `LLMProvider` (synthèse de texte) pour pouvoir changer de modèle sans toucher au reste
- [ ] Implémentation **modèle local** pour le développement (ex. Ollama), sans coût d'API
- [ ] Synthèse des 6 derniers mois des annonces via `LLMProvider`
- [ ] Bascule sur l'**API Claude** quand l'app sera mûre (clé API, suivi des coûts, cache des synthèses)

### Phase 6 — Packaging personnel
- [ ] Build PyInstaller → `StockScreener.app` (frontend embarqué)
- [ ] Icône, nom, dossier de données dans Application Support
- [ ] Script `make app` / tâche de build reproductible

### Plus tard
- [ ] Module **Hype**, à brancher sur les outils maison
- [ ] Source de données payante si yfinance devient insuffisante (EODHD, FMP…)
- [ ] Distribution à des proches : compte Apple Developer, signature, notarisation, mises à jour
- [ ] Mode sombre
- [ ] Webapp (même frontend, FastAPI déployé, authentification)

---

## Développement

Prérequis : [Homebrew](https://brew.sh), puis `brew install uv node`.

```bash
make install   # dépendances Python (uv) et frontend (npm)
make dev       # app en mode dev : fenêtre native + Vite (hot reload) + API sur :8765
make run       # app comme en prod : build du frontend, servi par FastAPI
make serve     # serveur seul, à ouvrir dans un navigateur
make check     # lint (ruff, svelte-check) + tests — à lancer avant chaque commit
```

- En mode dev, la fenêtre a l'inspecteur web activé (clic droit › Inspecter l'élément).
- Catalogue des composants : `#/composants` (hors navigation).
