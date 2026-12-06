# Cours et taux de change

Comment l'application récupère les cours (et les taux de change), les garde en cache et les
remet à jour. Les schémas sont en [Mermaid](https://mermaid.js.org/).

| Quoi | Où |
|---|---|
| Interface `PriceProvider` | `backend/stock_screener/providers/prices.py` |
| Implémentation yfinance | `backend/stock_screener/providers/yfinance_prices.py` |
| Barres, convention de date, passage à l'hebdo (Polars) | `backend/stock_screener/domain/bars.py` |
| Devises (sous-unités, tickers de change) | `backend/stock_screener/domain/currency.py` |
| Synchronisation du cache, lecture | `backend/stock_screener/prices/service.py` |
| Synchronisation à la main | `backend/stock_screener/prices/__main__.py` (`make prices`) |
| Tables `price_bar` et `fx_bar` | voir [base-de-donnees.md](base-de-donnees.md) |
| Tests | `tests/test_prices.py` |

**Ce qui est fait :** la couche fournisseur, le cache et la synchronisation, avec leurs tests.
**Étape suivante** (roadmap, phase 1) : rafraîchissement automatique (au lancement, puis
périodique pendant la séance), routes HTTP des cours, calculs avec les cours (valeur,
plus-value latente, perf du jour, poids).

---

## 1. Vue d'ensemble

```mermaid
flowchart LR
    subgraph Sources
        YF["Yahoo Finance<br/>(yfinance)"]
    end
    subgraph Backend
        P["PriceProvider<br/>(interface)"] --- YP["YFinanceProvider"]
        S["prices/service.py<br/>sync_tracked / sync_listings"]
        L["load_bars<br/>quotes_as_of"]
    end
    YF --> YP
    S -->|history| P
    S -->|écrit| B[(price_bar)] & FX[(fx_bar)]
    B & FX --> L
    L --> API["/api/status<br/>(« Cours au … »)"]
    L -.->|étape suivante| CALC["Valeur, plus-value latente,<br/>perf du jour, graphiques"]
```

Le frontend ne contacte jamais Yahoo : il lit le cache via l'API locale. Hors ligne, ou si
Yahoo répond mal, l'application continue avec ce qu'elle a en cache.

---

## 2. L'interface `PriceProvider`

Une seule méthode, pour qu'on puisse passer à une source payante (EODHD, FMP…) sans toucher
au reste, et la simuler facilement en test :

```python
class PriceProvider(Protocol):
    name: str

    def history(
        self,
        tickers: list[str],
        interval: BarInterval,
        start: datetime,
        end: datetime | None = None,
    ) -> FetchResult: ...


@dataclass
class FetchResult:
    bars: dict[str, list[Bar]]  # par ticker, triées
    errors: dict[str, str]  # ticker -> message ; un échec partiel ne bloque pas le reste
```

- Intervalles demandés au fournisseur : **`5m`** et **`1d`**. L'hebdo n'est jamais demandé :
  il est calculé à partir du quotidien (§5).
- Pas de méthode « cours actuel » : le **dernier cours** est la dernière barre 5 min en
  cache, la **variation du jour** se calcule par rapport à la clôture quotidienne de la veille.
  Moins de méthodes, moins de choses qui cassent.

---

## 3. L'implémentation yfinance

| Point | Choix |
|---|---|
| Appels | Un `yf.download` **groupé** par lot de tickers : moins de risques d'être limité par Yahoo |
| Échec de l'appel entier (réseau, limitation) | 2 nouvelles tentatives, à 2 s puis 4 s, puis une erreur pour chaque ticker |
| Ticker sans données | Erreur pour ce ticker seulement (« aucune donnée ») |
| Lignes à `NaN` | Écartées (séance non clôturée, jour férié d'une place dans un lot mixte) |
| Ajustements | `auto_adjust=False` et colonne `Close` : **non ajustés des dividendes** (comparables au PRU), mais ajustés des divisions par Yahoo |
| Places | Celle du ticker de la cotation de référence (`listing.is_pricing = 1`) : `EL.PA`, `ASML.AS`, `NVDA`… |
| Heures | Converties en UTC |
| Devise | Celle de la cotation, telle quelle (`GBp` reste en pence) ; conversion au moment de valoriser |

En quotidien, yfinance interprète les dates de début dans le fuseau de chaque place : on lui
passe des dates (pas des heures), avec un jour de marge.

Constaté sur des données réelles : sur les taux de change, Yahoo donne parfois une clôture
légèrement au-dessus du plus haut. Sans conséquence (seule la clôture est gardée), mais le
test réseau ne vérifie la cohérence OHLC que sur les actions.

---

## 4. Convention d'horodatage

| Intervalle | `ts` stocké | Exemple |
|---|---|---|
| `5m` | Instant réel du début de la barre, en UTC | `2026-12-04T08:00:00Z` (9 h à Paris) |
| `1d` | **Date de séance de la place, à minuit UTC** | `2026-12-04T00:00:00Z` |
| hebdo (calculé) | Lundi de la semaine, à minuit UTC | `2026-11-30T00:00:00Z` |

Pourquoi pas « minuit à Paris » pour le quotidien ? Converti en UTC, il tombe **la veille**
(`2026-12-03T23:00:00Z`), et passe à 22:00Z en été : une source d'erreurs à chaque
comparaison de dates. Une barre quotidienne représente une date, pas un instant.

---

## 5. Hebdomadaire : calculé à partir du quotidien

`domain/bars.py` → `weekly_from_daily`, avec Polars (`group_by_dynamic`, semaines du lundi) :
ouverture du premier jour, plus haut et plus bas de la semaine, clôture du dernier jour,
somme des volumes connus.

- **Une seule source de vérité** : les moyennes mobiles hebdo (vues 3 et 5 ans) restent
  cohérentes avec le quotidien.
- **Un appel réseau de moins.**
- Une semaine qui commence un mardi (lundi férié) reste datée du lundi ; la semaine en
  cours est incluse, incomplète.
- L'intervalle `1wk` reste autorisé par le schéma de `price_bar` mais n'est pas utilisé.

---

## 6. Synchronisation du cache

`prices/service.py` :
- `sync_tracked(session, provider)` : toutes les valeurs suivies ;
- `sync_listings(session, provider, listings)` : des cotations précises (page Analyse plus
  tard, `make prices` avec des tickers).

### Quelles valeurs

Les **valeurs suivies** sont celles qui ont des transactions (y compris les positions soldées,
pour l'historique de performance) et celles qui sont dans une poche. Pour chacune, on prend
la cotation de référence. Une valeur sans cotation de référence ou sans ticker est listée
dans `SyncReport.unpriced`. Les autres valeurs seront chargées à la demande (phase 4).

### Déroulement

```mermaid
flowchart TD
    A([sync]) --> B["Valeurs suivies → cotations de référence<br/>+ devises utiles (hors EUR)"]
    B --> C["Quotidien : départ = avant-dernière barre en cache<br/>ou profondeur initiale"]
    C --> D["Appels groupés par jour de départ"]
    D --> E{"Une barre close a changé<br/>de plus de 1 % ?"}
    E -- oui --> F["Vider le cache de la cotation<br/>(1d et 5m) et tout recharger"]
    E -- non --> G["Écrire (écrase l'existant)"]
    F --> H
    G --> H["5 minutes : même principe"]
    H --> I["Purge du 5 min de plus de 10 jours"]
    I --> J([COMMIT + compte rendu])
```

| Règle | Valeur | Pourquoi |
|---|---|---|
| Profondeur quotidienne au premier chargement | 5 ans, **ou depuis la première transaction** si elle est plus ancienne | Vues 3 et 5 ans, perf depuis l'ouverture d'une position |
| Profondeur 5 min au premier chargement | 7 jours | Vues « Jour » et « Semaine » ; Yahoo ne garde que 60 jours en 5 min |
| Mise à jour | Repart de l'**avant-dernière** barre en cache | La dernière (séance en cours) change jusqu'à la clôture : on l'écrase |
| Écriture | `INSERT … ON CONFLICT DO UPDATE`, par paquets de 500 | Rejouer une synchronisation ne crée pas de doublon |
| Conservation du 5 min | 10 jours | Le cache reste petit |
| Appels | Un appel groupé par jour de départ commun | En pratique : un pour les mises à jour, un pour les premiers chargements |

Ordre de grandeur constaté : premier chargement de 3 valeurs = ~5 400 barres (≈ 1 280 jours
+ ~500 barres de 5 min chacune) ; le passage suivant n'en réécrit qu'une quinzaine.

### Divisions d'actions

Après une division, Yahoo **réajuste tout l'historique** : les barres en cache ne
correspondent plus. À chaque mise à jour, on compare l'avant-dernière barre quotidienne en
cache (séance terminée, donc qui ne devrait pas bouger) avec celle que renvoie Yahoo. Au-delà
de **1 %** d'écart, on vide le cache de la cotation (quotidien et 5 min) et on recharge tout
l'historique. La cotation apparaît dans `SyncReport.reloaded`.

> **Limite connue.** Seuls les cours sont corrigés. La quantité et le PRU du journal de
> transactions ne sont pas ajustés automatiquement après une division : les événements sur
> titres (divisions, regroupements) seront traités plus tard.

### Échecs

Un ticker en échec est listé dans `SyncReport.failures`, son cache est **conservé** et les
autres valeurs sont quand même mises à jour. Hors ligne, tous les tickers sont en échec et le
cache reste intact.

---

## 7. Taux de change

Pour valoriser une valeur cotée en devise, il faut le taux EUR/devise :

- table **`fx_bar`** (migration `0003`) : `(currency, interval, ts, close)` ;
- `close` = **unités de devise pour 1 €**, la même convention que `trade.fx_rate`
  (ticker Yahoo `EURUSD=X`) : un cours en USD se divise par ce taux pour passer en euros ;
- synchronisé en même temps que les cours, en quotidien et en 5 min, pour chaque devise des
  cotations suivies (hors EUR), sur la même profondeur que la valeur la plus ancienne ;
- **sous-unités** : `GBp` (pence), `ILA`, `ZAc` sont ramenées à leur devise principale (`GBP`
  ÷ 100…) par `domain/currency.py`. On ne stocke que le taux de la devise principale ;
- pas de contrôle de division, évidemment.

---

## 8. Lecture

- `load_bars(session, listing_id, interval, start=None)` : barres en cache d'une cotation,
  triées ; `1wk` est calculé à partir du quotidien.
- `quotes_as_of(session)` : horodatage des derniers cours (dernière barre 5 min, sinon
  dernière séance). Renvoyé par `GET /api/status` dans `quotes_as_of` pour l'affichage
  « Cours au … », avec `data_source` (le nom du fournisseur).

---

## 9. Tests et outils

| Commande | Quoi |
|---|---|
| `make test` / `make check` | Tests sans réseau : faux fournisseur en mémoire (`FakeProvider`) et DataFrames synthétiques au format yfinance |
| `make test-network` | Un test sur les vrais services (`EL.PA`, `ASML.AS`, `NVDA`, `EURUSD=X`), exclu par défaut (`-m 'not network'`). À lancer de temps en temps pour savoir si Yahoo a changé quelque chose |
| `make prices` | Synchronise les valeurs suivies **dans ta base** et affiche le compte rendu |
| `make prices TICKERS="EL.PA NVDA"` | Pareil pour des cotations précises (elles doivent être dans le référentiel) |

Cas couverts par les tests : conversion des DataFrames (dates de séance, UTC, `NaN`, ticker
absent, colonnes à un ou deux niveaux), nouvelles tentatives, valeurs suivies, profondeur
initiale (5 ans / première transaction), mise à jour incrémentale et barre du jour écrasée,
division détectée et historique rechargé, échec sans perte du cache, purge du 5 min, hebdo,
taux de change, `quotes_as_of` et `/api/status`.

---

## 10. Limites connues

- yfinance n'est pas officiel : différé d'environ 15 min, peut casser ou limiter les appels.
  Le cache et le test réseau sont les garde-fous ; l'interface permet de changer de source.
- Divisions : cours corrigés, journal de transactions non ajusté (voir §6).
- Valeurs très peu liquides d'Euronext Access : parfois sans cours sur Yahoo (« aucune
  donnée »), voir [referentiel-valeurs.md](referentiel-valeurs.md).
- Dividendes : pas encore de source (voir le README).
