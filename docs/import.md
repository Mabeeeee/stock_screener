# Import des transactions : saisie manuelle et avis PDF Fortuneo

Comment le journal de transactions est alimenté : par une **saisie manuelle** (historique sans
avis) ou par l'**import des avis PDF Fortuneo** (avis d'opérations et avis récapitulatifs de
TTF). Pourquoi les avis plutôt que le CSV : voir le README, « Import des transactions ».

| Quoi | Où |
|---|---|
| Comptes, saisie, suppression (une seule porte d'entrée vers le journal) | `backend/stock_screener/transactions/service.py` |
| Lecture des avis (texte, type, nombres, contrôles) | `backend/stock_screener/importers/fortuneo.py` |
| Aperçu et validation de l'import | `backend/stock_screener/importers/service.py` |
| Routes HTTP | `backend/stock_screener/api/transactions.py`, `api/imports.py` |
| Écrans | `frontend/src/routes/Overview.svelte` (boutons, journal), `routes/Import.svelte` |
| Modale de saisie, choix d'une valeur | `frontend/src/lib/components/ManualEntryModal.svelte`, `ValuePicker.svelte` |
| Avis synthétiques des tests | `tests/fortuneo_samples.py` |

---

## 1. Vue d'ensemble

```mermaid
flowchart LR
    M["Saisie manuelle<br/>(modale)"] --> J["transactions/service.py<br/>validation"]
    P["Avis PDF<br/>(glisser-déposer, dossier)"] --> L["importers/fortuneo.py<br/>lecture + contrôles"]
    L --> A["importers/service.py<br/>aperçu : statut par ligne"]
    A -->|"validation"| J
    A -->|"TTF"| TT[(ttf)]
    J --> T[(trade)]
    T --> C["PRU, valeur, performances<br/>(docs/calculs.md)"]
    J -. "trigger()" .-> R["Rafraîchissement des cours<br/>(docs/cours.md)"]
```

Le journal fait foi : aucune quantité ni aucun PRU n'est stocké, tout est recalculé à partir des
transactions (voir [base-de-donnees.md](base-de-donnees.md), § 4). Après chaque écriture, le
rafraîchissement des cours est relancé : une nouvelle valeur a ses cours dans la minute.

---

## 2. Comptes

Un compte = un numéro de compte Fortuneo et un type (**PEA** ou **CTO**). Le nom et l'adresse
du titulaire, présents sur les avis, ne sont jamais lus ni stockés.

- **À l'import**, un numéro de compte inconnu est annoncé dans l'aperçu (« Nouveau compte PEA
  n° … ») et créé à la validation. Le type est **lu sur l'avis** (`VOTRE COMPTE PEA N° …`) ;
  ce qui n'est pas un PEA est un CTO.
- **À la saisie manuelle**, on choisit un compte existant ou « Nouveau compte… » (numéro tel
  qu'il figure sur les avis, pour que les imports ultérieurs le retrouvent).

---

## 3. Saisie manuelle

Bouton **« Importer manuellement une valeur »** au-dessus du tableau des positions (Vue
d'ensemble). La valeur se choisit avec la recherche du référentiel ; si elle n'y est pas,
« Chercher sur Internet (Yahoo) » la trouve et l'ajoute au référentiel quand on la choisit.

### Position (quantité + PRU)

Pour reprendre l'historique ancien sans avis. Champs : valeur, compte, quantité, **PRU frais
inclus en €** (celui affiché par Fortuneo), date d'ouverture (facultative), note.

Elle crée une transaction d'**ouverture** (`OPENING`) de montant `quantité × PRU`, arrondi au
centime :

| Date d'ouverture | Enregistrée à | Dans les performances |
|---|---|---|
| Renseignée | 00:00 heure de Paris ce jour-là | Un achat au PRU à cette date |
| Absente | L'instant de la saisie (`date_known = 0`) | Entre **au cours du marché** à cet instant |

**Pourquoi « au cours du marché » sans date.** Enregistrée au PRU le jour de la saisie, une
position achetée 50 € qui cote 100 € ferait apparaître +100 % de gain *aujourd'hui*, ce qui est
faux. Entrée à sa valeur de marché, elle ne crée aucun gain le jour de la saisie ; la courbe de
cette position commence ce jour-là. Le PRU, lui, reste ton PRU (plus-value latente exacte).
Détail du calcul dans [calculs.md](calculs.md), § 3.

**Poches** (facultatif) : si des poches existent, des cases permettent d'y ranger la valeur
saisie (elle y est ajoutée après l'enregistrement, sans effet si elle y est déjà). Voir
[poches.md](poches.md).

### Achat ou vente

Pour compléter l'historique à la main. Champs : sens, date, heure de Paris (facultative :
midi par défaut), quantité, cours **en devise de cotation**, frais en €, taux de change (pour
une valeur hors euro : unités de devise pour 1 €, comme sur les avis), montant net de l'avis
(facultatif), note.

| Montant | Calcul |
|---|---|
| Brut € | `quantité × cours ÷ diviseur ÷ taux` (diviseur 100 pour une cotation en pence, `GBp`) |
| Net € (achat) | `brut + frais` |
| Net € (vente) | `brut − frais` |

Si le montant net de l'avis est saisi, **c'est lui qui fait foi** (c'est le montant réellement
débité ou crédité) ; un écart de plus d'un centime avec le calcul est signalé.

### Règles de validation

| Refusé | Signalé (enregistré quand même) |
|---|---|
| Quantité, cours ou PRU ≤ 0 ; frais négatifs | Vente de plus de titres que détenus à cette date (historique incomplet : saisir une ouverture ?) |
| Valeur inconnue, ou sans cotation de référence | Montant net saisi différent du calcul |
| Valeur hors euro sans taux de change | |
| Date d'ouverture dans le futur ; heure sans fuseau | |

### Modifier, supprimer

Le journal (Vue d'ensemble, carte « Transactions », à déplier) liste toutes les transactions,
de la plus récente à la plus ancienne. Une transaction **ne se modifie pas**, sauf sa note : on la supprime et on la
ressaisit. Pour une transaction importée, on la supprime puis on réimporte son avis : les
données restent celles de l'avis.

---

## 4. Lecture des avis Fortuneo

### Format constaté

Mise en page relevée sur des avis réels (PDF texte, pas de scan), telle que `pdfplumber`
l'extrait, une information par ligne :

```text
AVIS D'OPÉRATIONS
VOTRE COMPTE PEA N° 0000000000 …                 ← type et numéro de compte
¢ ACTION : ASML HOLDING (NL0010273215)            ← valeur : puce, nom, ISIN
25-11-2026 Référence 00F0000000000101             ← date + référence unique
09:12:34 Sens Vente comptant - Exécution unique   ← heure de Paris, sens
Modalité Limité
Marché Comptant
Lieu d'exécution EURONEXT AMSTERDAM
Quantité 1 Cours 1 175,40 €
Montant Brut 1 175,40 €
Courtage et Commission 4,11 €                     ← frais : toute ligne « libellé montant € »
Montant NET 1 171,29 € 1 171,29 €                 ←   entre le brut et le net
```

```text
AVIS RECAPITULATIF DE LA TAXE SUR LES
TRANSACTIONS FINANCIERES
¾ ESSILORLUXOTTICA (FR0000121667)
20-11-2026 Prélèvement TTF                        ← ou « Taxe Transaction Financière »
Quantité compensée soumise à la TTF : 6
Montant global soumis à la TTF : 1 050,60 €
Taux de TTF : 0,40 %
Montant de la TTF: 4,20
```

À retenir :
- un avis peut contenir plusieurs valeurs, et plusieurs opérations par valeur ; la ligne de
  valeur n'est **pas répétée** quand ses opérations continuent (même sur la page suivante) :
  la valeur en cours est gardée jusqu'à la suivante ;
- les opérations ne sont **pas triées par heure** ; la date de l'avis n'est pas forcément celle
  des opérations : on se fie à la date et à l'heure de chaque opération ;
- un titre étranger peut être acheté **en euros** sur une autre place (Sivers, suédoise,
  achetée à Francfort en €) : la devise de la transaction est celle du cours sur l'avis, pas
  celle de la cotation de référence ;
- les puces `¢` et `¾` sont des glyphes de police mal décodés ; `¾` est un caractère
  « alphanumérique » pour Python, d'où une expression régulière qui accepte n'importe quel
  caractère non blanc en tête de ligne ;
- les nombres sont au format français : espaces (insécables compris) entre milliers, virgule.

### Étapes

1. **Texte** de toutes les pages avec `pdfplumber`, en mémoire (le fichier n'est jamais écrit).
2. **Type d'avis** d'après le titre : opérations, TTF, ou inconnu (fichier listé avec
   « Type d'avis non reconnu », ignoré).
3. **Compte** : première ligne `VOTRE COMPTE … N° …`.
4. **Lecture ligne à ligne** (tableau ci-dessus). Une opération se termine à son « Montant
   NET » : le texte légal qui suit n'est pas lu.
5. **Contrôles de cohérence**, qui ne bloquent jamais en silence :

| Contrôle | Tolérance |
|---|---|
| `quantité × cours ÷ taux ≈ brut` | 1 centime (5 centimes avec un taux de change) |
| `brut + frais = net` (achat), `brut − frais = net` (vente) | 1 centime |
| `assiette × taux = TTF` | 1 centime |
| Champs présents : heure et sens, quantité et cours, brut, net | — |
| Cours hors euro : taux de change lisible | — |

**Avis en devise.** Aucun avis réel en devise n'était disponible : la ligne de taux est
reconnue sous les formes `Taux de change …`, `Cours de change …` ou `Change …`, à confirmer
au premier avis en devise. Si le taux n'est pas lu, l'opération est « à vérifier » ; importée
quand même, elle prend le taux qui redonne le brut de l'avis (signalé).

### Places d'exécution

`Lieu d'exécution` est traduit en code MIC (`EURONEXT PARIS` → `XPAR`, `FRANCFORT` → `XFRA`,
`NASDAQ` → `XNAS`…, table `VENUES` de `fortuneo.py`). Il sert à préférer la bonne cotation
quand Yahoo en propose plusieurs, et renseigne `trade.listing_id` si la valeur est cotée à
cette place dans le référentiel. Une place absente de la table n'empêche rien.

---

## 5. Aperçu puis validation

### Aperçu (`POST /api/imports/preview`)

Rien n'est écrit en base, pas même les valeurs trouvées sur Yahoo. Chaque opération et chaque
TTF devient une ligne :

| Statut | Signification | Par défaut |
|---|---|---|
| **Nouvelle** | Prête à importer | Cochée |
| **Déjà importée** | Même `Référence` sur ce compte ; pour la TTF, même compte + valeur + jour. Ou en double dans les fichiers déposés | Ignorée |
| **Valeur inconnue** | ISIN introuvable : la choisir avec la recherche | Cochée une fois la valeur choisie |
| **À vérifier** | Un contrôle de cohérence a échoué (motif affiché) | Décochée ; « quand même » pour l'importer |
| **Illisible** | Champ indispensable manquant, ou numéro de compte introuvable | Jamais importée |

**ISIN → valeur**, une fois par ISIN :
1. le référentiel local (`instrument.isin`) ;
2. sinon une **recherche Yahoo par ISIN** (seul l'ISIN part sur Internet). Le résultat coté à
   la place d'exécution de l'avis est préféré, sinon le premier ; les autres restent proposés
   (« Autre cotation… »). La valeur est ajoutée au référentiel **à la validation**, avec son
   ISIN ;
3. sinon (aucun résultat, ou Yahoo injoignable) : « Valeur inconnue », choix manuel. L'ISIN est
   alors enregistré sur la valeur choisie (si elle n'en avait pas) : le prochain import la
   reconnaîtra directement.

**Informations** (n'empêchent pas l'import) : valeur qui sera ajoutée au référentiel ; TTF sans
achat de la valeur ce jour-là (avis d'opérations pas encore importé ? La TTF entrera dans le
PRU dès que l'achat sera importé, l'ordre d'import n'a pas d'importance).

L'aperçu est gardé **en mémoire** par l'API (les 10 derniers) jusqu'à sa validation ; après
un redémarrage, il faut redéposer les avis.

### Validation (`POST /api/imports/{id}/commit`)

Le corps donne une décision par ligne : `include` (cochée ou non), `force` (importer une ligne
à vérifier), `instrument_id` (valeur choisie à la main). Dans l'ordre :

1. création des comptes inconnus ;
2. ajout au référentiel des valeurs proposées par Yahoo, ISIN des valeurs choisies à la main ;
3. écriture des opérations **dans l'ordre chronologique** (pour que le contrôle « vente de plus
   que détenu » voie les achats du même lot), puis des TTF, en une seule transaction SQLite ;
   chaque ligne est revérifiée contre les doublons (un aperçu validé deux fois n'importe rien
   de plus) ;
4. relance du rafraîchissement des cours.

Le résultat donne, par ligne : importée, non importée (motif) ou en erreur, avec les
avertissements (ventes sur un historique incomplet notamment).

Une opération importée garde ses montants **tels que sur l'avis** : brut, frais, net, taux. Elle
porte `source = FORTUNEO_PDF` et `source_ref = Référence`, ce que la contrainte
`UNIQUE(account_id, source, source_ref)` protège aussi en base.

---

## 6. Écrans

**Vue d'ensemble** (voir [vue-ensemble.md](vue-ensemble.md)) : les boutons « Importer des
avis » et « Importer manuellement une valeur » (modale, § 3) sont dans l'en-tête du tableau des
positions ; le journal des transactions est dans une carte dépliable sous les positions.

**Import des avis** (`#/import`) :
- zone de **glisser-déposer** (plusieurs PDF), bouton **« Choisir des fichiers »** ;
- **« Importer un dossier »** : tous les `Ereleve*.pdf` du dossier choisi (les autres fichiers
  sont ignorés et comptés). Ceux déjà importés ressortent en « Déjà importée » : on peut
  redéposer tout le dossier à chaque fois ;
- l'aperçu : nombre de lignes par statut, comptes à créer, avis illisibles, puis le tableau
  des lignes (case à cocher, statut, date et heure, opération, valeur lue et valeur retenue,
  quantité, cours, frais, net ou montant de TTF, motifs) ;
- après validation : le bilan et les lignes à regarder.

Les fichiers sont envoyés à l'API locale en base64 dans du JSON (pas de dépendance
`python-multipart`) ; limite de 5 Mo par fichier et 500 fichiers par dépôt.

---

## 7. Routes HTTP

| Route | Rôle |
|---|---|
| `GET /api/accounts` | Comptes |
| `POST /api/accounts` | Créer un compte : `{number, kind: PEA\|CTO, label?}` |
| `GET /api/transactions?instrument_id=&account_id=` | Journal, du plus récent au plus ancien |
| `POST /api/transactions/opening` | Position d'ouverture : `{account_id, instrument_id, quantity, pru_eur, opened_on?, note?}` |
| `POST /api/transactions` | Achat ou vente : `{account_id, instrument_id, kind, executed_at, quantity, price, fees_eur?, fx_rate?, net_eur?, note?}` |
| `PATCH /api/transactions/{id}` | Modifier la note : `{note}` |
| `DELETE /api/transactions/{id}` | Supprimer une transaction |
| `POST /api/imports/preview` | Aperçu : `{files: [{name, content_base64}]}` |
| `POST /api/imports/{id}/commit` | Validation : `{decisions: {ligne: {include, force, instrument_id}}}` |

Les montants sont des décimaux en texte (`"1054.28"`), comme en base. Une saisie refusée répond
422 avec un message lisible (`detail`), affiché tel quel par l'interface ; les avertissements
d'une saisie acceptée sont dans `warnings`.

---

## 8. Tests et données personnelles

**Aucun avis réel dans le dépôt** (nom, adresse, numéro de compte) : `Ereleve*.pdf` est dans le
`.gitignore`. La lecture a été calée sur de vrais avis lus en local, puis reproduite dans des
avis **synthétiques** (`tests/fortuneo_samples.py`, titulaire et compte inventés) : deux pages
avec une valeur qui continue, opérations dans le désordre, exécution fractionnée, titre
étranger acheté en euros, avis en dollars, chiffres incohérents, avis tronqué, avis inconnu.
Dans les tests, le « PDF » est directement ce texte (`extract_text` remplacé).

| Fichier | Couvre |
|---|---|
| `tests/test_transactions.py` | Comptes, ouverture avec ou sans date, achats et ventes (euro, dollar, pence), net qui fait foi, vente > détenu, suppression, routes |
| `tests/test_import.py` | Lecture, statuts, doublons (base et lot), ligne forcée, valeur trouvée sur Yahoo ou choisie à la main (ISIN retenu), Yahoo injoignable, TTF dans le PRU, routes |
| `tests/test_calculs.py` | Ouverture sans date : aucun faux gain le jour de la saisie |

---

## 9. Limites connues

- **Avis en devise** : format de la ligne de taux supposé (§ 4), à confirmer sur un vrai avis.
- **Opérations sur titres** (regroupements, divisions, changements d'ISIN) : non gérées. Une
  ligne provisoire comme `LATECOERE PROV. RGPT 2023` est rapprochée par Yahoo de la valeur
  actuelle ; vérifier la valeur proposée dans l'aperçu.
- **Dividendes** : pas de source (pas d'avis PDF), voir la roadmap.
- **Avis scannés** : non pris en charge (pas d'OCR) ; Fortuneo fournit des PDF texte.
- Un aperçu non validé est perdu au redémarrage de l'application.
