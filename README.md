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
| Source de cours et de comptes | [yfinance](https://github.com/ranaroussi/yfinance) (derrière les interfaces `PriceProvider` et `FundamentalsProvider`) | Gratuit pour démarrer, remplaçable par une API payante |
| Frontend | Vite + Svelte + TypeScript | Le design est en HTML/CSS : transposition directe |
| Graphiques | [Lightweight Charts](https://github.com/tradingview/lightweight-charts) (Apache 2.0) | Chandeliers, volume, moyennes mobiles ; plugins pour les tracés |
| Analyse IA (LLM) | Modèle local en dev (Ollama, `qwen3:30b`) → API Claude en production | Pas de coût pendant le développement ; derrière une interface `LLMProvider` |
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
│       ├── providers/          # sources : cours, comptes (yfinance), annonces (AMF, presse…)
│       ├── prices/             # cache des cours et des taux, synchronisation, rafraîchissement
│       ├── portfolio/          # portefeuille valorisé : positions, performances, mini-courbes
│       ├── transactions/       # comptes et journal : saisie manuelle, suppression
│       ├── importers/          # import des avis PDF Fortuneo (opérations, TTF)
│       ├── referential/        # liste Euronext, recherche locale et en ligne (Yahoo)
│       ├── analysis/           # analyse d'une action : barre latérale, fiche, graphique, tracés
│       ├── research/           # recherche avancée : santé financière, annonces, analyse IA
│       └── db/                 # modèles SQLModel, migrations SQL, cache
├── docs/                       # documentation technique (base, référentiel…)
├── frontend/                   # Vite + Svelte + TS (build → servi par FastAPI)
│   └── src/
│       ├── lib/                # composants (PerfChart, PositionsTable…), formats, état partagé
│       └── routes/             # overview, pockets, analysis, research
└── tests/
```

- En dev : `vite dev` (hot reload) + FastAPI ; pywebview pointe sur le serveur Vite.
- En prod : le frontend est buildé en statique et servi par FastAPI sur `127.0.0.1`.
- Données utilisateur : `~/Library/Application Support/StockScreener/`.
- Base de données, migrations et calcul du PRU : voir [docs/base-de-donnees.md](docs/base-de-donnees.md).
- Référentiel des valeurs et recherche : voir [docs/referentiel-valeurs.md](docs/referentiel-valeurs.md).
- Cours, taux de change et cache : voir [docs/cours.md](docs/cours.md).
- Valorisation et performances : voir [docs/calculs.md](docs/calculs.md).
- Saisie manuelle et import des avis PDF : voir [docs/import.md](docs/import.md).
- Vue d'ensemble (KPI, courbe, positions) : voir [docs/vue-ensemble.md](docs/vue-ensemble.md).
- Poches thématiques (cartes, valeurs suivies, modale) : voir [docs/poches.md](docs/poches.md).
- Analyse d'une action (barre latérale, fiche, chandeliers, tracés) : voir [docs/analyse.md](docs/analyse.md).
- Recherche avancée (santé financière, indicateurs, source des comptes) : voir [docs/recherche.md](docs/recherche.md).
- Annonces (sources, classement, presse, dirigeants, gratuité) : voir [docs/annonces.md](docs/annonces.md).
- Analyse IA (dossier, consignes, modèle local Ollama, panneau) : voir [docs/ia.md](docs/ia.md).

### Principes

- **Le portefeuille est un journal de transactions**, pas une liste de positions figées :
  quantités et PRU en sont dérivés.
- **Aucun appel réseau depuis le frontend** : tout passe par l'API locale (cache, quotas).
- **Les sources de données sont interchangeables** (`PriceProvider`, `FundamentalsProvider`,
  `FilingsSource`, `PressSource`, `InsiderSource`, `LLMProvider`).
- **Toutes les sources sont gratuites et sans clé** pour l'instant (Yahoo, info-financiere.gouv.fr,
  AMF, Google Actualités) : voir les conditions dans [docs/annonces.md](docs/annonces.md).
- Données yfinance : non officielles, différées d'environ 15 min, susceptibles de casser.
  Le cache SQLite permet de continuer à fonctionner hors ligne.

### Import des transactions

Trois sources alimentent le journal de transactions :

| Source | Usage |
|---|---|
| Saisie manuelle d'une position | Reprendre l'historique ancien (point de départ) |
| Avis d'opérations PDF Fortuneo | Toutes les nouvelles transactions, à la seconde près |
| Avis récapitulatifs de TTF (PDF) | Taxe sur les transactions financières, pour un PRU exact |

Les dividendes n'ont pas de source pour l'instant (pas d'avis PDF trouvé) : à traiter plus tard.

**Pourquoi pas le CSV Fortuneo.** L'export CSV ne donne pas l'heure d'exécution : impossible
de savoir dans quel ordre ont eu lieu deux opérations du même jour. Les avis d'opérations PDF
donnent l'heure, l'ISIN, une référence unique, le détail des frais, le taux de change et la
place d'exécution.

**Saisie manuelle.** Un bouton « Importer manuellement une valeur » (Vue d'ensemble) :
recherche de la valeur, quantité, PRU (frais inclus) et date d'ouverture facultative. Pour
respecter le principe du journal, la saisie crée une **transaction d'ouverture**
(quantité × PRU) : PRU, performances et ventes ultérieures fonctionnent sans cas particulier.
Sans date, la position entre dans les performances **au cours du marché** le jour de la saisie
(pas de faux gain). La même modale permet de saisir un achat ou une vente sans avis, et de
ranger la valeur dans des poches existantes.

Détail de la saisie, de la lecture des avis, de l'aperçu et des écrans :
[docs/import.md](docs/import.md).

**Format des avis Fortuneo** (constaté sur des avis réels, PDF texte, pas de scan) :
- un avis couvre une séance et peut contenir plusieurs valeurs et plusieurs opérations par
  valeur ; l'en-tête de valeur `NOM (ISIN)` n'est **pas répété** quand ses opérations
  continuent sur la page suivante ;
- chaque opération : date + `Référence`, heure, sens (achat/vente), modalité, place
  (Euronext Paris, Amsterdam, Francfort, NASDAQ…), quantité, cours (2 ou 3 décimales, en
  devise), taux de change si devise étrangère, montant brut €, courtage, montant net € ;
- la date de l'avis n'est pas celle des opérations, et les opérations ne sont **pas triées
  par heure** : on trie toujours sur la date et l'heure de chaque opération ;
- la TTF n'y figure pas : elle fait l'objet d'un avis récapitulatif séparé, **par valeur et
  par jour** (quantité compensée, assiette, taux, montant), sans référence d'ordre ;
- les fichiers s'appellent tous `Ereleve (n).pdf` et se téléchargent un par un.

**Chaîne d'import :**
1. **Extraction** du texte avec `pdfplumber`, sans en-têtes ni pieds de page.
2. **Détection** du type d'avis par son titre : opérations, TTF ou inconnu (listé, ignoré).
3. **Lecture ligne à ligne** : la valeur en cours suit d'une page à l'autre ; nombres au
   format français (espaces insécables, virgule décimale).
4. **Contrôles de cohérence** : `qté × cours / taux ≈ brut`, `brut ± frais = net`,
   `assiette × taux = TTF`. Une opération qui échoue est marquée « à vérifier », jamais
   importée en silence : c'est le garde-fou si Fortuneo change sa mise en page.
5. **ISIN → valeur** : référentiel local Euronext, puis recherche Yahoo **par ISIN** (seul
   l'ISIN est envoyé), puis choix manuel via la barre de recherche ; la correspondance est
   mémorisée. (OpenFIGI, envisagé au départ, a été écarté : voir
   [docs/referentiel-valeurs.md](docs/referentiel-valeurs.md).)
6. **Dédoublonnage** : par `Référence` pour les opérations, par (compte, ISIN, date) pour la TTF.
7. **Aperçu puis import** : statut par ligne (nouvelle, déjà importée, à vérifier, valeur
   inconnue), validation par l'utilisateur.

**TTF et PRU.** La TTF est stockée à part et répartie, au calcul du PRU, sur les achats de la
valeur ce jour-là au prorata des montants. L'ordre d'import des avis n'a donc pas d'importance.
L'aperçu signale une TTF sans achat de la valeur ce jour-là.

**Interface.** Glisser-déposer de plusieurs PDF et **« Importer un dossier »** (tous les
`Ereleve*.pdf` d'un dossier, ceux déjà importés sont ignorés).

**Données personnelles.** Seul le numéro de compte est conservé (distinguer PEA et CTO) ;
nom et adresse sont ignorés, les PDF ne quittent pas la machine. Les tests utilisent des avis
**synthétiques** reproduisant la structure réelle : aucun avis réel dans le dépôt.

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
- [x] Schéma SQLite : instruments, transactions (dont ouverture), TTF, poches, appartenances,
      cache de cours
- [x] `PriceProvider` + implémentation yfinance (plusieurs places : Paris, Amsterdam, Francfort,
      US…), intraday 5 min, quotidien, hebdo
- [x] Cache des cours et des taux de change, synchronisation incrémentale (voir docs/cours.md)
- [x] Rafraîchissement automatique (au lancement + toutes les 5 min pendant la séance de
      chaque place), actualisation manuelle depuis l'en-tête, routes HTTP des cours
- [x] Calculs du domaine : quantité, PRU frais inclus, plus-value réalisée, rejeu à une date
- [x] Calculs du domaine avec les cours : valeur, plus-value latente, perf. jour/période, poids
      (voir docs/calculs.md)
- [x] Référentiel des instruments (liste Euronext) + recherche nom / ticker / ISIN
- [x] Recherche en ligne (Yahoo) des valeurs hors Euronext, par nom ou par ISIN
- [x] Saisie manuelle : position d'ouverture (avec ou sans date) et transactions (achat, vente,
      frais), comptes PEA / CTO, suppression (voir docs/import.md)
- [x] ~~**TODO (moi)** : fournir des avis Fortuneo réels~~ (opérations, plusieurs valeurs, TTF)
- [x] Import des avis PDF Fortuneo (opérations + TTF) : lecture, contrôles, ISIN → valeur,
      dédoublonnage, aperçu puis validation (voir docs/import.md)
- [x] Répartition de la TTF dans le PRU
- [x] Tests unitaires des calculs

### Phase 2 — Vue d'ensemble
- [x] KPI : valeur du portefeuille, plus-value latente (€ et %), plus-value réalisée,
      variation sur la période
- [x] Graphique de performance (Lightweight Charts), 8 périodes (Jour, Semaine, 1 mois, 3 mois,
      6 mois, YTD, 3 ans, 5 ans), axe du temps à l'heure de Paris, infobulle au survol
- [x] Bascule % / € (courbe, variation, colonnes Perf.)
- [x] Tableau des positions (Qté, PRU, Cours, Valeur, Perf. totale, Perf. jour, poids) trié par valeur
- [x] Bouton « Importer manuellement une valeur » au-dessus du tableau
- [x] Écran d'import des avis PDF : glisser-déposer, import d'un dossier, aperçu puis validation
- [x] Sparklines de tendance (jour / mois)
- [x] Journal des transactions dépliable sous les positions ; rechargement à l'arrivée de
      nouveaux cours ; préférences d'affichage mémorisées (voir docs/vue-ensemble.md)
- [x] Tests Vitest des fonctions du frontend (heure de Paris, formats)

### Phase 3 — Poches
- [x] Cartes des poches avec variation sur la période et sparkline
- [x] Détail d'une poche : KPI (dont plus-value réalisée et poids dans le portefeuille),
      graphique, tableau des valeurs
- [x] Valeurs suivies (non détenues) dans une poche : cours, variation, mini-courbe
- [x] Modale de création/modification : nom + sélection des valeurs (multi-appartenance)
- [x] Suppression d'une poche (les transactions restent)
- [x] Poches proposées dans la saisie manuelle ; préférences partagées avec la Vue d'ensemble
      (voir docs/poches.md)
- [ ] Réordonner les cartes (plus tard)

### Phase 4 — Analyse d'une action
- [x] Barre latérale : recherche (insensible aux accents, clavier), Mon portefeuille, Consultées
      récemment (en base, 12 valeurs) ; lien depuis les tableaux (voir docs/analyse.md)
- [x] Fiche : cours, variation du jour, séance, plus haut/bas 52 semaines, volume moyen 3 mois,
      ma position (PRU, perf. totale, poids, réalisé), poches ; cours chargés à l'ouverture
      (voir docs/analyse.md)
- [x] Graphique en chandeliers + volume : 5 min (Jour), 30 min (Semaine), quotidien, hebdo
      (3 et 5 ans), légende au survol
- [x] Moyennes mobiles 10/50/100/200 (à partir de 3 mois ; en semaines sur 3 et 5 ans),
      calculées sur tout l'historique, couleurs validées
- [x] Outils de tracé : ligne de tendance, ligne horizontale, gomme, tout effacer — persistés
      par action, en instants et prix (voir docs/analyse.md)
- [x] Lien vers la recherche avancée

### Phase 5 — Recherche avancée
- [x] Santé financière : CA, EBITDA, résultat net, dette nette, free cash-flow sur les 4 derniers
      exercices annuels (yfinance, cache 7 jours, bouton Actualiser) ; profil banque / assurance
      avec « non applicable » (voir docs/recherche.md)
- [x] Indicateurs dérivés : marge EBITDA, dette nette / EBITDA (code couleur), croissance annuelle
      moyenne du CA, plus marge opérationnelle et nette, FCF / RN, investissements / CA, ROE,
      BPA, dividendes / RN, fonds propres / bilan (voir docs/recherche.md)
- [x] Graphique d'évolution par indicateur : barres par exercice, choix dans une liste ou par
      clic sur une ligne des tableaux, infobulle (voir docs/recherche.md)
- [x] Annonces sur 6 mois : collecte (info-financiere.gouv.fr par ISIN, presse via Google
      Actualités et Yahoo filtrée sur les médias pour investisseurs, cache 1 h), doublons
      français / anglais, filtres Tout / Résultats / Communiqués / Presse / Vie du titre /
      Dirigeants, nom recherché modifiable par valeur (voir docs/annonces.md)
- [x] Déclarations des dirigeants (AMF, base BDIF) : achats, ventes, attributions, montant
      et cours moyen lus dans chaque déclaration (voir docs/annonces.md)
- [x] Valorisation : capitalisation, valeur d'entreprise, PER, VE/EBITDA, rendements FCF et
      dividende, cours / actif net, à chaque clôture d'exercice et au dernier cours (voir
      docs/recherche.md)
- [x] Annonces : 10 par page, pages suivantes et précédentes
- [x] Interface `LLMProvider` (synthèse de texte) pour pouvoir changer de modèle sans toucher au reste
- [x] Implémentation **modèle local** pour le développement (Ollama, `qwen3:30b`), sans coût d'API
- [x] Analyse IA dans un panneau à droite : synthèse enregistrée et questions, à partir d'un
      dossier (comptes, valorisation, cours, titres des annonces, texte des publications de
      résultats), avertissement permanent « pas un conseil » (voir docs/ia.md)
- [ ] Bascule sur l'**API Claude** quand l'app sera mûre (clé API, suivi des coûts, cache des synthèses)

### Phase 6 — Packaging personnel
- [ ] Build PyInstaller → `StockScreener.app` (frontend embarqué)
- [ ] Icône, nom, dossier de données dans Application Support
- [ ] Script `make app` / tâche de build reproductible

### Plus tard
- [ ] Module **Hype**, à brancher sur les outils maison
- [ ] Source de données payante si yfinance devient insuffisante (EODHD, FMP…) : notamment
      **comptes trimestriels / semestriels** et plus de 4 exercices (voir docs/recherche.md)
- [ ] **Indicateurs propres aux banques et assureurs** : PNB publié, coût du risque, coefficient
      d'exploitation, ratio CET1 (pour l'instant : « non applicable », voir docs/recherche.md)
- [ ] Distribution à des proches : compte Apple Developer, signature, notarisation, mises à jour
- [ ] **Filtre par compte** (PEA / CTO) dans la Vue d'ensemble et les courbes : pour l'instant les
      comptes sont additionnés (voir docs/calculs.md)
- [ ] **Source des dividendes** : pas d'avis PDF trouvé ; tant qu'ils manquent, les performances
      sont un peu sous-estimées
- [ ] Mode sombre
- [ ] Webapp (même frontend, FastAPI déployé, authentification)

---

## Développement

Prérequis : [Homebrew](https://brew.sh), puis `brew install uv node`. Pour l'analyse IA :
[Ollama](https://ollama.com) puis `ollama pull qwen3:30b` (18 Go, voir [docs/ia.md](docs/ia.md)).

```bash
make install   # dépendances Python (uv) et frontend (npm)
make dev       # app en mode dev : fenêtre native + Vite (hot reload) + API sur :8765
make run       # app comme en prod : build du frontend, servi par FastAPI
make serve     # serveur seul, à ouvrir dans un navigateur
make check     # lint (ruff, svelte-check) + tests — à lancer avant chaque commit
make prices    # synchronise les cours dans ta base (TICKERS="EL.PA NVDA" pour en choisir)
make test-network  # test sur les vrais services (Yahoo), hors make check
```

- En mode dev, la fenêtre a l'inspecteur web activé (clic droit › Inspecter l'élément).
- Catalogue des composants : `#/composants` (hors navigation).
