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
| Horaires de séance des places | `backend/stock_screener/prices/sessions.py` |
| Rafraîchissement automatique (thread) | `backend/stock_screener/prices/refresher.py` |
| Dernier cours et variation du jour | `backend/stock_screener/domain/quotes.py` |
| Routes HTTP des cours | `backend/stock_screener/api/prices.py` |
| « Cours au … » et bouton d'actualisation | `frontend/src/lib/components/AppHeader.svelte`, état partagé `frontend/src/lib/status.svelte.ts` |
| Tables `price_bar` et `fx_bar` | voir [base-de-donnees.md](base-de-donnees.md) |
| Tests | `tests/test_prices.py`, `tests/test_refresher.py` (faux fournisseur : `tests/price_fakes.py`) |

**Ce qui est fait :** la couche fournisseur, le cache et la synchronisation (§2 à §8), le
rafraîchissement automatique et manuel, le dernier cours et les routes HTTP (§9 à §12), avec
leurs tests.
**Suite :** les calculs avec les cours (valeur en euros, plus-value latente, perf du jour et
sur une période, poids) s'appuient sur ce cache : voir [calculs.md](calculs.md).

---

## 1. Vue d'ensemble

```mermaid
flowchart LR
    subgraph Sources
        YF["Yahoo Finance<br/>(yfinance)"]
    end
    subgraph Backend
        R["PriceRefresher<br/>(thread : lancement,<br/>puis 5 min en séance)"]
        P["PriceProvider<br/>(interface)"] --- YP["YFinanceProvider"]
        S["prices/service.py<br/>sync_listings"]
        L["load_bars, latest_quote<br/>quotes_as_of"]
    end
    subgraph Frontend
        H["En-tête : « Cours au … »<br/>+ bouton d'actualisation"]
    end
    YF --> YP
    R -->|quoi et quand| S
    S -->|history| P
    S -->|écrit| B[(price_bar)] & FX[(fx_bar)]
    B & FX --> L
    L --> API["/api/status, /api/quotes,<br/>/api/listings/{id}/bars"]
    API --> H
    H -->|POST /api/prices/refresh| R
    L --> CALC["Valorisation et performances<br/>(calculs.md)"]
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
- Pas de méthode « cours actuel » : le **dernier cours** et la **variation du jour** se
  déduisent des barres en cache (§10). Moins de méthodes, moins de choses qui cassent.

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
- `sync_listings(session, provider, listings)` : des cotations précises (`make prices` avec
  des tickers).

### Quelles valeurs

Les **valeurs suivies** (`tracked_instrument_ids`) sont :
- celles qui ont des transactions (y compris les positions soldées, pour l'historique de
  performance) ;
- celles qui sont dans une poche ;
- celles **consultées récemment** dans l'Analyse (table `recent_view`, 12 au plus, voir
  [analyse.md](analyse.md)). C'est ainsi qu'une valeur quelconque a ses cours **à la
  demande** : ouvrir sa fiche la rend suivie, et le rafraîchissement la charge aussitôt.

Pour chacune, on prend la cotation de référence. Une valeur sans cotation de référence ou
sans ticker est listée dans `SyncReport.unpriced`. Les autres valeurs n'ont pas de cours.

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
  triées ; `1wk` est calculé à partir du quotidien. Le graphique en chandeliers de l'Analyse
  lit tout le quotidien (pour les moyennes mobiles) et regroupe le 5 min en 30 min pour la
  période Semaine (voir [analyse.md](analyse.md) §6).
- `latest_quote(session, listing_id)` : dernier cours et variation du jour (§10).
- `listings_without_daily(session, ids)` : cotations sans aucun cours en cache (§9).
- `quotes_as_of(session)` : horodatage des derniers cours (dernière barre 5 min, sinon
  dernière séance). Renvoyé par `GET /api/status` dans `quotes_as_of` pour l'affichage
  « Cours au … », avec `data_source` (le nom du fournisseur).

---

## 9. Rafraîchissement automatique

### Horaires de séance (`prices/sessions.py`)

| Places | Fuseau | Séance (heure locale) |
|---|---|---|
| Euronext Paris, Amsterdam, Bruxelles, Milan ; Xetra, Madrid, Vienne, Suisse, Stockholm | local | 9:00 – 17:30 |
| Euronext Lisbonne, Dublin ; Londres | local | 8:00 – 16:30 |
| Oslo | Europe/Oslo | 9:00 – 16:20 |
| Copenhague / Helsinki | local | 9:00 – 17:00 / 10:00 – 18:30 |
| Francfort, Munich, Stuttgart (parquets) | Europe/Berlin | 8:00 – 22:00 |
| NASDAQ, NYSE, NYSE American, Arca, Cboe, OTC ; Toronto | America/New_York ; America/Toronto | 9:30 – 16:00 |
| Place inconnue (`YH:xxx`) | Europe/Paris | 8:00 – 22:00 (large, sans risque) |

- Une place est **active** de l'ouverture jusqu'à **30 minutes après la clôture** : le temps
  du fixing de clôture et du différé de Yahoo, pour récupérer la vraie clôture du jour.
- Jours de semaine seulement. **Les jours fériés ne sont pas gérés** (choix assumé) : une
  synchronisation un jour férié ne trouve rien de nouveau et ne coûte qu'un appel, contre une
  table de fériés à maintenir pour chaque place.
- Les fuseaux viennent de `zoneinfo` : les changements d'heure sont gérés, y compris les
  semaines de mars et d'octobre où l'écart Paris – New York est de 5 h au lieu de 6.

### Le rafraîchisseur (`prices/refresher.py`)

`PriceRefresher` tourne dans un thread, démarré par `app.py` juste après l'ouverture de la
base (en parallèle de la mise à jour du référentiel Euronext) et arrêté à la fermeture.

```mermaid
flowchart TD
    W([Réveil : chaque minute,<br/>ou tout de suite après un clic]) --> L{Synchronisation<br/>déjà en cours ?}
    L -- oui --> W
    L -- non --> F{Synchronisation<br/>complète demandée ?<br/>lancement, clic}
    F -- oui --> ALL["Toutes les valeurs suivies,<br/>marchés ouverts ou non"]
    F -- non --> N["Valeurs suivies sans aucun cours<br/>(une tentative par lancement)"]
    N --> D{5 min depuis la<br/>dernière mise à jour ?}
    D -- oui --> A["+ cotations dont la place est active"]
    D -- non --> T
    A --> T{Quelque chose<br/>à faire ?}
    ALL --> S
    T -- oui --> S["sync_listings<br/>(cours + taux des devises concernées)"]
    T -- non --> E["État : places ouvertes,<br/>prochaine mise à jour"]
    S --> E
    E --> W
```

| Règle | Valeur | Pourquoi |
|---|---|---|
| Au lancement | Toutes les valeurs suivies, marchés ouverts ou non | Rattraper la clôture de la veille, un Mac resté éteint |
| Fréquence en séance | **5 minutes**, seulement les places actives | Usage de Yahoo modéré ; avec 15 min de différé et des barres de 5 min, aller plus vite n'apporterait presque rien |
| Hors séance | Rien | |
| Valeur suivie sans aucun cours | Chargée tout de suite, même hors séance, **une seule tentative par lancement** | Une nouvelle position a ses cours sans attendre ; un ticker sans données ne sollicite pas Yahoo toutes les minutes |
| Réveil de la boucle | Chaque minute | Au réveil du Mac, une mise à jour en retard est faite tout de suite |
| Concurrence | Une seule synchronisation à la fois (verrou) | Un clic pendant une mise à jour automatique ne crée pas de doublon |
| Échec | Gardé dans l'état, nouvel essai au cycle suivant | Le cache n'est jamais vidé |

`trigger()` demande une synchronisation complète immédiate, sans l'attendre : c'est ce
qu'utilise le bouton d'actualisation, ainsi que la création ou la modification d'une poche.

`wake()` réveille seulement la boucle, **sans** synchronisation complète : le passage suivant
charge tout de suite les valeurs suivies qui n'ont encore aucun cours. C'est ce qu'utilise
l'ouverture d'une fiche dans l'Analyse (`POST /api/analysis/recent`) : les cours d'une valeur
jamais vue arrivent en 2 à 3 s, sur 5 ans d'historique. Sans réveil, une valeur sans cours
serait de toute façon chargée dans la minute.

**État** (`RefreshState`, en mémoire) :

| Champ | Sens |
|---|---|
| `pending` | Synchronisation complète demandée, pas encore commencée |
| `running` | Synchronisation en cours |
| `last_started_at`, `last_success_at` | Dernier démarrage, dernière réussite |
| `last_error` | Dernière synchronisation en échec total (hors ligne…) ou erreur inattendue ; `null` sinon |
| `failures` | Tickers en échec lors de la dernière synchronisation (échec partiel) |
| `next_run_at` | Prochaine mise à jour ; `null` si aucune place suivie n'est en séance |
| `open_markets` | Codes MIC des places suivies actuellement actives |

---

## 10. Dernier cours et variation du jour

`domain/quotes.py` → `compute_quote(daily, intraday)`, appelé par `service.latest_quote` :

- **Prix** : la clôture de la barre quotidienne de la séance la plus récente. Yahoo la met à
  jour en direct pendant la séance, et c'est la seule à contenir la **clôture officielle**.
  Constaté sur EL.PA : la dernière barre 5 min (17:25) est à 170,80 €, la clôture du fixing
  de 17:35 à 171,70 €. Prendre la barre 5 min aurait faussé le cours de toute la soirée.
- **Heure du cours** (`as_of`) : la dernière barre 5 min de cette séance, sinon la date de
  séance.
- Si Yahoo n'a pas encore créé la barre quotidienne de la séance (lundi matin), le prix vient
  de la dernière barre 5 min.
- **Référence de la variation** : la clôture quotidienne de la séance **précédente** (le
  lundi, celle du vendredi). Avant l'ouverture, on affiche donc la séance de la veille et sa
  variation.
- **Cours ancien** (`stale`) : la place est en séance mais le cours a plus de **40 minutes**
  (différé Yahoo + barre de 5 min + cycle de 5 min, avec de la marge). Jamais pour une valeur
  sans ticker, qui n'aura de toute façon pas de cours.

Le prix est dans la devise de cotation : la conversion en euros (avec `fx_bar`) viendra avec
les calculs de valorisation.

---

## 11. Routes HTTP (`api/prices.py`)

| Route | Rôle |
|---|---|
| `GET /api/prices/status` | État du rafraîchissement (§9) |
| `POST /api/prices/refresh` | Lance une synchronisation complète et répond tout de suite, **202** avec l'état (`pending: true`). Un premier chargement peut prendre plus de 10 s : suivre `/api/prices/status` ou `/api/status` |
| `GET /api/quotes?instrument_ids=1,2,3` | Pour chaque valeur, dans l'ordre demandé : cotation, ticker, devise, `price`, `previous_close`, `change`, `change_pct` (ratio), `as_of`, `stale`. Champs à `null` si la valeur n'a pas de cotation de référence ou pas encore de cours ; 422 si un identifiant n'est pas un nombre |
| `GET /api/listings/{id}/bars?interval=5m\|1d\|1wk&start=YYYY-MM-DD` | Barres en cache, au **format de Lightweight Charts** ; 404 si la cotation n'existe pas, 422 sur un intervalle inconnu |
| `GET /api/status` | En plus de `quotes_as_of` : `prices_refreshing` (demandée ou en cours) et `prices_error` (dernier échec) |

Les routes du rafraîchissement répondent **503** s'il n'est pas démarré (tests, serveur
sans base).

**Format des barres** : directement celui qu'attend Lightweight Charts, sans conversion côté
frontend :

```json
{"listing_id": 12, "ticker": "EL.PA", "currency": "EUR", "interval": "1d",
 "bars": [{"time": "2026-12-04", "open": 170.85, "high": 173.1, "low": 168.25,
           "close": 171.7, "volume": 613848}]}
```

`time` est une date `YYYY-MM-DD` en quotidien et en hebdo (notre convention `T00:00:00Z` se
traduit directement), et un horodatage en **secondes UTC** en 5 min.

---

## 12. Frontend : « Cours au … » et actualisation

L'état partagé `status.svelte.ts` (`serverStatus`) interroge `/api/status` **toutes les
60 s**, et toutes les 3 s pendant une mise à jour. L'en-tête (`AppHeader.svelte`) l'affiche ;
la Vue d'ensemble se recharge quand `quotes_as_of` change (voir
[vue-ensemble.md](vue-ensemble.md), § 6) :

| Situation | Affichage |
|---|---|
| Synchronisation demandée ou en cours | « Mise à jour des cours… », icône qui tourne |
| Cours en cache | « Cours au 4 déc. 2026, 17:25 » |
| Dernière synchronisation en échec | « Cours au … · mise à jour impossible », en couleur de baisse ; le détail de l'erreur au survol |
| Aucun cours | « Aucun cours chargé » |
| API locale injoignable | « Serveur local injoignable » |

Le bouton d'actualisation (icône à droite du libellé) appelle `POST /api/prices/refresh`. Il
est désactivé pendant une mise à jour. L'animation est coupée si macOS demande de réduire
les animations.

Le client (`frontend/src/lib/api.ts`) expose aussi `quotes()` et `bars()`, prêts pour la Vue
d'ensemble et la page Analyse.

---

## 13. Tests et outils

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

Et pour le rafraîchissement (`tests/test_refresher.py`, horloge simulée, sans thread sauf un
test de démarrage / arrêt) : horaires de séance (ouverture, marge après la clôture,
week-end, New York vu de Paris, changement d'heure décalé, place inconnue), dernier cours
(en séance, clôture officielle après la clôture, lundi, avant l'ouverture, quotidien seul),
synchronisation complète au lancement, seulement les places actives toutes les 5 min, rien
hors séance, réveil tardif, nouvelle valeur chargée tout de suite et une seule fois, échec
gardé puis effacé, erreur inattendue, actualisation manuelle, une synchronisation à la fois,
routes HTTP (états, 202, 503, 404, 422, format des barres).

---

## 14. Limites connues

- yfinance n'est pas officiel : différé d'environ 15 min, peut casser ou limiter les appels.
  Le cache et le test réseau sont les garde-fous ; l'interface permet de changer de source.
- Divisions : cours corrigés, journal de transactions non ajusté (voir §6).
- Valeurs très peu liquides d'Euronext Access : parfois sans cours sur Yahoo (« aucune
  donnée »), voir [referentiel-valeurs.md](referentiel-valeurs.md).
- Dividendes : pas encore de source (voir le README).
- Jours fériés non gérés (un appel inutile ces jours-là), demi-séances (veilles de Noël…)
  traitées comme des séances normales.
- L'état du rafraîchissement est en mémoire : il repart de zéro à chaque lancement.
