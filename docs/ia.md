# Analyse IA d'une valeur

Dans la **Recherche avancée** (`#/recherche/<id>`), le bouton **Analyse IA** ouvre un panneau
à droite. Un modèle de langage y lit un **dossier** préparé par l'application (comptes,
valorisation, cours, annonces, publications de résultats) et rédige :
- une **synthèse** de la valeur, sur demande, enregistrée ;
- des **réponses aux questions** de l'utilisateur, sur le même dossier.

Le modèle tourne **en local** pendant le développement (Ollama, aucun coût), derrière une
interface `LLMProvider` qui permettra de passer à l'API Claude sans toucher au reste.

**Ce n'est pas un outil de conseil.** Le panneau affiche en permanence que la réponse est une
opinion générée par un modèle, pas un conseil en investissement, et que le modèle peut se
tromper. La consigne au modèle va dans le même sens (pas de recommandation d'achat ou de
vente, pas d'objectif de cours). Le dossier ne contient **aucune donnée personnelle** (PRU,
plus-value, poids dans le portefeuille).

| Quoi | Où |
|---|---|
| Panneau (synthèse, conversation, dossier) | `frontend/src/lib/components/AiPanel.svelte` (dans `routes/Research.svelte`) |
| Flux NDJSON, historique, Markdown sûr (fonctions pures) | `frontend/src/lib/ai.ts` (+ `ai.test.ts`) |
| Routes HTTP | `backend/stock_screener/api/research.py` |
| Synthèse, conversation, état, empreinte | `backend/stock_screener/research/ai.py` |
| Dossier (texte envoyé au modèle, fonction pure) | `backend/stock_screener/research/dossier.py` |
| Consignes au modèle | `backend/stock_screener/research/prompts.py` |
| Texte des publications de résultats (PDF) | `backend/stock_screener/research/documents.py` |
| Interface du modèle | `backend/stock_screener/providers/llm.py` |
| Modèle local | `backend/stock_screener/providers/ollama.py` |
| Réglages (modèle, hôte, contexte, température) | `backend/stock_screener/config.py` |
| Tables | `document_text`, `ai_summary` (migration `0009`, voir [base-de-donnees.md](base-de-donnees.md)) |
| Tests | `tests/test_ai.py` (sans modèle ni réseau) |

---

## 1. Mise en page

```text
┌ Santé financière ───────────── [Actualiser] [Analyse IA] ┐ ┌ Analyse IA ─────────── × ┐
│ …                                                         │ │ qwen3:30b · local         │
├ Évolution ────────────────────────────────────────────────┤ │ ⓘ Opinion générée par un  │
├ Comptes annuels / Indicateurs / Valorisation ─────────────┤ │   modèle… pas un conseil  │
├ Annonces (10 par page) ───────────────────────────────────┤ │ Synthèse    [Régénérer]   │
│ …                                                         │ │ Générée le … par …        │
└───────────────────────────────────────────────────────────┘ │ ▸ Raisonnement du modèle  │
                                                              │ ### Faits marquants …     │
                                                              │ Questions                 │
                                                              │ [Le prix est-il cohérent…]│
                                                              │ ┌──────────────┐ [Envoyer]│
                                                              │ Données envoyées au modèle│
                                                              └───────────────────────────┘
```

- **Panneau** de 400 px, fixe pendant le défilement de la page. Sous 1 100 px de large, il
  passe par-dessus la page. Ouvert ou fermé : gardé d'une visite à l'autre (`localStorage`,
  clé `research-ai-panel`).
- **Synthèse** : « Générer la synthèse », puis « Régénérer ». La dernière est enregistrée et
  réaffichée à l'ouverture, avec sa date et le modèle. Si les comptes ou les annonces ont
  changé depuis, elle est signalée (« régénère-la »). Le cours, qui bouge sans cesse, ne
  rend pas une synthèse dépassée.
- **Questions** : suggestions au départ, puis saisie libre (Entrée pour envoyer, Maj+Entrée
  pour aller à la ligne). La conversation n'est **pas enregistrée** : elle est vidée au
  changement de valeur.
- **Pendant la génération** : l'étape en cours (« Lecture des publications de résultats
  (2/4)… », « Réflexion… », « Rédaction… »), puis le texte au fil de l'eau. **Arrêter** coupe
  la requête ; le modèle s'arrête aussi (le flux est fermé jusqu'à Ollama).
- **Raisonnement du modèle** : repliable sous chaque réponse (Qwen réfléchit avant de
  répondre, en anglais le plus souvent).
- **Données envoyées au modèle** : affiche le dossier complet (transparence, mise au point).
- **Modèle absent** : le panneau dit quoi faire (« lance Ollama », « `ollama pull …` »).

Les réponses sont rendues en Markdown simple (titres, listes, gras) par `renderMarkdown`,
qui **échappe tout le HTML** du texte du modèle.

---

## 2. Le flux

```mermaid
flowchart TD
    B[Bouton Générer / question] --> P[Préparation du dossier]
    P --> F[Comptes et valorisation<br/>research/service.py, cache 7 j]
    P --> S[Cours et 52 semaines<br/>analysis/service.sheet]
    P --> A[Annonces<br/>research/announcements.read, cache]
    P --> D{PDF de résultats<br/>déjà lus ?}
    D -->|non| R[Téléchargement + 10 premières pages<br/>document_text]
    D -->|oui| C[Texte en cache]
    F & S & A & R & C --> X[Dossier Markdown<br/>research/dossier.py]
    X --> M[Consigne + dossier + question<br/>LLMProvider.chat]
    M -->|flux| N[NDJSON : status, thinking, text, done / error]
    N --> U[Panneau]
    M -->|synthèse complète| E[(ai_summary)]
```

Les données viennent **des caches de l'application** : ouvrir le panneau ne relit pas les
sources, sauf les comptes s'ils ont plus de 7 jours (comme l'écran) et les PDF de résultats
jamais lus.

---

## 3. Le dossier

Texte Markdown construit par `research/dossier.py`. Tous les chiffres y sont **déjà
calculés** par Python (ratios, multiples, écart au plus haut) : le modèle n'a rien à compter.

| Section | Contenu |
|---|---|
| Identité | Nom, ticker, ISIN, secteur, industrie, profil (industriel / financier), date du jour, sources |
| Marché | Dernier cours (heure de Paris), variation du jour, plus haut et plus bas sur 52 semaines, écart au plus haut |
| Comptes annuels | Les postes de l'écran, par exercice, en devise des comptes (`n.d.` si absent) |
| Indicateurs | Les ratios de l'écran par exercice (`n.s.` si non significatif), croissance annuelle moyenne |
| Valorisation | Capitalisation, valeur d'entreprise, PER, VE/EBITDA, rendements, cours/actif net : par exercice et « Actuel » (voir [recherche.md](recherche.md) §5 bis) |
| Dirigeants | Achats et ventes déclarés à l'AMF : titres, montant, cours moyen, déclarant |
| Annonces | **Titres** des 6 derniers mois, datés, par catégorie (résultats, communiqués, presse, vie du titre : 8 au plus) |
| Publications de résultats | Texte du début des PDF de résultats (§4) |

**Budget** : 70 000 caractères au plus (`MAX_CHARS`, environ 20 000 tokens). Au-delà, on
retire d'abord les titres de presse les plus anciens, puis on raccourcit les extraits de PDF
(1 500 caractères au moins chacun). Un dossier courant fait 30 000 à 50 000 caractères.

**Libellés explicites** : « PER (capitalisation / résultat net = cours / BPA) », « Trésorerie
brute (déjà déduite dans la dette nette) »… Sans eux, le modèle confond (le PER pris pour un
Plan d'Épargne Retraite, la trésorerie brute prise pour une trésorerie nette).

**Empreinte** (`fingerprint`) : condensé des comptes, des titres d'annonces et des
déclarations des dirigeants, **sans** le cours ni la date. Enregistrée avec la synthèse,
elle permet de la signaler comme dépassée.

---

## 4. Publications de résultats

`research/documents.py` lit les PDF des annonces **Résultats** déposées sur
info-financiere.gouv.fr (communiqués de résultats, rapports semestriels et annuels,
information trimestrielle) :

| Règle | Valeur | Pourquoi |
|---|---|---|
| Documents lus | les 4 plus récents des 6 mois (`MAX_DOCUMENTS`) | un même titre déposé deux fois n'est lu qu'une fois |
| Pages | les 10 premières (`MAX_PAGES`) | un rapport fait 50 pages et plus ; chiffres clés, faits marquants et perspectives sont au début |
| Longueur | 12 000 caractères par document (`MAX_CHARS`) | budget du dossier |
| Cache | `document_text`, par URL, pour toujours | un document publié ne change plus |
| Échec | noté, nouvel essai après 1 h | hors ligne, on n'insiste pas |

Le texte est extrait par pdfplumber (même fonction que pour les déclarations de l'AMF,
`providers/news.pdf_text`) : quelques espaces mal placés, sans gêne pour le modèle.

Pour qu'un communiqué de résultats soit bien rangé en **Résultats**, le classement des
annonces reconnaît aussi les périodes abrégées suivies d'une année (« S1 2026 », « 9M
2026 », « T3 2026 », « Q3 2026 », voir [annonces.md](annonces.md)).

---

## 5. Consignes

`research/prompts.py` : la consigne système (en français), suivie du dossier. Elle demande
au modèle :
1. de s'appuyer **uniquement** sur le dossier, de citer les chiffres avec leur exercice, de
   ne rien recalculer et de n'avancer aucun montant absent ; de vérifier l'exercice et
   l'unité (M, Md) de chaque chiffre ; de ne parler de trésorerie nette que si la dette nette
   est négative ;
2. de dire quand une donnée manque, et de ne pas prétendre connaître le contenu d'un
   article dont il n'a que le titre ;
3. de donner une **opinion argumentée, jamais un conseil** : pas de recommandation, pas
   d'objectif de cours, pas de « potentiel de hausse » ; arguments pour et contre, points à
   surveiller ;
4. de juger le prix en comparant les multiples actuels à **leur propre historique** et à la
   dynamique des résultats et du free cash-flow (pas de données sur les concurrents) ;
5. de répondre en Markdown simple ;
6. face à une demande de conseil personnel, de rappeler que la décision appartient à
   l'utilisateur.

La **synthèse** a une structure fixe : *Faits marquants · Santé financière · Valorisation ·
Points de vigilance · En résumé* (400 à 600 mots).

Dans la conversation, la dernière synthèse enregistrée est placée en tête (« Fais la
synthèse de cette valeur. » puis la synthèse), suivie des 12 derniers échanges au plus
(`MAX_HISTORY`, messages coupés à 4 000 caractères).

---

## 6. Le modèle local (Ollama)

### Installation

1. Installer Ollama : [ollama.com](https://ollama.com) (application macOS), ou
   `brew install ollama` puis `ollama serve`.
2. Télécharger le modèle : `ollama pull qwen3:30b` (18 Go).
3. Lancer l'application : le panneau indique si Ollama répond et si le modèle est là.

### Le modèle choisi : `qwen3:30b`

Qwen3 30B-A3B, version « thinking » 2507, quantifié en Q4_K_M. Modèle **MoE** : environ
3 milliards de paramètres actifs par token, donc rapide pour sa taille, avec le raisonnement
d'un 30B. Bon français, contexte natif de 262k tokens. Tient en mémoire avec 48 Go
(modèle ~19 Go + contexte).

Cette version **réfléchit toujours** avant de répondre, même si on le lui interdit
(`think: false`) : sa réflexion arriverait alors mêlée à la réponse. Le client demande donc
`think: true` dès que le modèle a la capacité « thinking » (lue une fois avec `/api/show`),
ce qui la sépare de la réponse (champ `message.thinking`).

### Réglages

| Réglage | Valeur | Variable d'environnement |
|---|---|---|
| Hôte | `http://localhost:11434` | `STOCK_SCREENER_OLLAMA_HOST` |
| Modèle | `qwen3:30b` | `STOCK_SCREENER_LLM_MODEL` |
| Contexte (`num_ctx`) | 32 768 tokens | `STOCK_SCREENER_LLM_CONTEXT` |
| Température | 0,2 | `STOCK_SCREENER_LLM_TEMPERATURE` |
| Maintien en mémoire (`keep_alive`) | 15 min | — |

- **Contexte** : sans `num_ctx`, Ollama utilise une petite fenêtre et **coupe le début du
  prompt sans prévenir** (la consigne et le dossier). 32k couvrent le dossier (~20k au plus),
  la conversation et la réflexion.
- **Température basse** : réponses plus factuelles et stables d'une fois à l'autre. Qwen
  conseille 0,6 en mode réflexion (une température trop basse peut faire tourner en boucle
  certains modèles) : à remonter si on observe des répétitions.
- **Cache du préfixe** : la consigne et le dossier sont identiques d'une question à l'autre ;
  Ollama réutilise ce début déjà lu (mesuré : 17 490 tokens sur 17 491 en cache à la 2e
  question).

### Temps de réponse mesurés (MacBook M5 Pro, 48 Go)

| Étape | Durée |
|---|---|
| Chargement du modèle (première question après 15 min sans usage) | ~20 s |
| Lecture d'un dossier de ~17 000 tokens (première fois) | ~20 s |
| Lecture des 4 PDF de résultats (première fois pour la valeur) | quelques secondes |
| Génération | ~24 tokens/s avec ce contexte |
| Synthèse complète (réflexion ~1 200 tokens + texte) | **2 à 3 min** |
| Question de suivi (dossier en cache) | **30 s à 1 min 30** |

### Limites connues

- Un modèle local de cette taille **se trompe parfois** : unité (« 400 Md » pour un contrat
  de 400 millions), exercice confondu dans une comparaison, formule de conseil malgré la
  consigne. D'où l'avertissement permanent et le rappel de vérifier dans les tableaux.
- **Presse : titres seulement**, pas le contenu des articles.
- **PDF : 10 premières pages** des 4 publications de résultats les plus récentes.
- Valorisation « Actuel » : nombre d'actions et comptes **du dernier exercice publié**.
- Pas de comparaison avec les concurrents (aucune donnée sectorielle dans l'application).

---

## 7. Passer à un autre modèle

- **Autre modèle Ollama** : `ollama pull <modèle>` puis `STOCK_SCREENER_LLM_MODEL=<modèle>`.
  Un modèle sans réflexion (par exemple `qwen3:30b-a3b-instruct-2507-q4_K_M`) répond plus
  vite, mais raisonne moins sur la valorisation.
- **API Claude** (plus tard) : écrire une implémentation de `LLMProvider`
  (`providers/llm.py` : `name`, `model`, `status()`, `chat(messages)` qui produit des
  `Chunk("thinking" | "text", …)`), puis la passer à `create_app(llm_provider=...)`. Il
  faudra une clé d'API, le suivi des coûts et garder le cache des synthèses.

---

## 8. API

| Méthode | Route | Rôle |
|---|---|---|
| `GET` | `/api/research/instruments/{id}/ai` | État : fournisseur, modèle, `reachable`, `model_ready`, `detail` (quoi faire), dernière synthèse (`content`, `created_at`, `model`, `stale`). 404 si la valeur est inconnue |
| `GET` | `/api/research/instruments/{id}/ai/dossier` | Le dossier, en texte (`text/plain`) |
| `POST` | `/api/research/instruments/{id}/ai/summary` | Génère la synthèse et l'enregistre. Flux NDJSON |
| `POST` | `/api/research/instruments/{id}/ai/chat` | `{messages: [{role: "user" \| "assistant", content}]}`, terminé par une question. Flux NDJSON. 422 si la conversation est mal formée |

Flux NDJSON (`application/x-ndjson`), une ligne JSON par événement :

| `type` | Champs | Sens |
|---|---|---|
| `status` | `text` | Étape en cours (préparation, lecture des PDF, lecture du dossier) |
| `thinking` | `text` | Morceau du raisonnement du modèle |
| `text` | `text` | Morceau de la réponse |
| `done` | `created_at`, `model` (synthèse) | Fin normale |
| `error` | `message` | Le modèle n'a pas répondu (Ollama arrêté, modèle absent…) |

La session de base du flux est ouverte par la route elle-même (pas par la dépendance
`get_session`), pour rester valable pendant toute la génération.

---

## 9. Tests

`tests/test_ai.py`, sans modèle ni réseau :
- dossier : sections, formats (montants, %, multiples, heure de Paris), sans comptes ni
  cours, pas de donnée personnelle, budget (presse ancienne retirée d'abord, extraits
  raccourcis) ;
- publications : nettoyage du texte, sélection (catégorie, fenêtre, doublons, limite),
  cache et nouvel essai après 1 h ;
- service avec `FakeLLM` : dossier depuis la base, synthèse enregistrée, `stale` après une
  nouvelle annonce (mais pas après un changement de cours), erreurs du modèle, conversation
  qui commence par la dernière synthèse, vérification de l'historique ;
- routes (flux NDJSON, 404, 422) ;
- client Ollama avec `httpx.MockTransport` : état (prêt, modèle absent, injoignable),
  flux raisonnement / texte, `think` selon la capacité du modèle, contexte et température
  envoyés, erreurs HTTP et en cours de flux.

`frontend/src/lib/ai.test.ts` : lecture NDJSON par morceaux coupés n'importe où, historique
envoyé (sans erreurs ni réponses vides), Markdown (structure, HTML échappé).

Essai réel (hors tests automatiques) : synthèse de VINCI et question sur Sanofi avec
`qwen3:30b`, sur une copie de la base.
