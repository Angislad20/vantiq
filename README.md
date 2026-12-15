# VANTIQ

**Plateforme de due diligence financière approfondie sur états financiers.**

VANTIQ aide les analystes et investisseurs à évaluer la qualité financière réelle d’une entreprise à partir de ses états financiers publiés (bilan, compte de résultat, tableau des flux de trésorerie, affectation du résultat) afin d’éclairer une décision d’investissement.

Son principe fondamental est strict : **aucun modèle de langage ne calcule, ne corrige ni n’invente de chiffre**. Tous les ratios, réconciliations comptables, détections de divergences et signaux de vigilance sont calculés de manière déterministe, puis reliés à leurs observations et pages sources avant toute synthèse.

> Le cas d’étude actuel porte sur les états financiers de **FILTISAC CI (2021–2024)**. Les PDF originaux et données locales sous `data/` ne sont pas versionnés dans le dépôt.

---

## Ce que fait VANTIQ

- **Synthèse décisionnelle de due diligence** : établit un statut prudent de préparation à l’investissement (*investigation requise*, *revue sous réserves*, *revue standard*) en mettant en évidence les points d’investigation prioritaires, les divergences entre résultat comptable et flux de trésorerie, les dégradations, les ruptures de tendance et les améliorations.
- **Analyse financière multi-exercices** : calcule et compare les indicateurs de rentabilité, liquidité, solvabilité, flux de trésorerie, croissance et distributions avec leurs formules exactes, unités normalisées et statuts de fiabilité (`reliable`, `conditional`, `unavailable`, `excluded`).
- **Contrôles comptables et détection d’anomalies** : vérifie l’équilibre bilanciel, les sous-totaux, la concordance de trésorerie et la dominance des éléments exceptionnels (HAO) sans jamais masquer une incohérence ni convertir une cellule vide en zéro.
- **Intelligence documentaire traçable** : ingère les états financiers PDF (texte natif et OCR), découpe les sections/tableaux en unités traçables et indexe séparément les **documents primaires publiés** et les **constats analytiques**.
- **Assistant Q&A sourcé et contrôlé** : répond aux questions d’analyste en français ou en anglais en vérifiant mécaniquement chaque valeur, signe, unité et citation avant affichage, et s’abstient explicitement lorsque les preuves manquent.
- **Fournisseurs IA interchangeables** : la couche de génération est découplée du cœur métier. Basculer entre la synthèse déterministe gratuite (sans LLM), un modèle local (**Ollama**) ou une API cloud (**OpenAI**, **Anthropic**) ne demande qu’une variable d’environnement.

---

## Architecture fonctionnelle

| Répertoire | Rôle |
| --- | --- |
| `financial_engine/` | Calcul déterministe des indicateurs financiers, règles de qualité et analyse de due diligence (`analyze_entity`). |
| `document_intelligence/` | Inventaire PDF, extraction native/OCR, segmentation documentaire et recherche lexicale à double index. |
| `financial_qa/` | Classification des questions, routage des sources, détection des contradictions/lacunes et construction de l’`EvidencePackage`. |
| `multilingual_v1/` | Détection linguistique FR/EN et terminologie financière contrôlée. |
| `financial_generation/` | Contrats de contexte, adaptateurs fournisseurs (`deterministic`, `ollama`, `openai`, `anthropic`, `fake`), validation des sorties et rendu déterministe des citations. |
| `vantiq_app/` | Service applicatif orchestrant l’analyse, les métriques et la chaîne Q&A. |
| `vantiq_api/` | API REST versionnée (`/api/v1/health`, `/companies`, `/metrics`, `/due-diligence`, `/questions`). |
| `web/` | Espace analyste interactif (synthèse décisionnelle, comparatif multi-exercices, assistant Q&A sourcé) testé avec Jest. |
| `docs/` | Documentation d’architecture, méthodologie financière, dictionnaire de données et guide de tests. |

Pour le détail technique et comptable : [architecture](docs/architecture.md), [méthodologie financière](docs/financial-methodology.md), [dictionnaire de données](docs/data-dictionary.md), [tests](docs/testing.md).

---

## Démarrage rapide

### Option A — Environnement reproductible Nix (recommandé)

```bash
nix develop
```

Commandes prêtes à l’emploi via `flake.nix` :

```bash
nix run .#api             # Démarre l'API en mode déterministe gratuit (port 8000)
nix run .#web             # Démarre l'espace analyste (port 5173)
nix run .#test-backend    # Exécute le linter et la suite de tests backend
nix run .#test-frontend   # Exécute les tests Jest et le build de production
```

### Option B — Lancement local manuel

1. Installer les dépendances backend dans `.venv` (`pip install -r requirements.txt`) et frontend dans `web/` (`npm install`).
2. Démarrer l’API avec la synthèse déterministe gratuite (aucune clé API ni charge GPU/CPU requise) :

```bash
VANTIQ_LLM_PROVIDER=deterministic .venv/bin/uvicorn vantiq_api.main:app --host 127.0.0.1 --port 8000
```

3. Démarrer l’interface analyste dans un second terminal :

```bash
cd web && npm run dev
```

Ouvrir `http://127.0.0.1:5173` (et la documentation OpenAPI interactive sur `http://127.0.0.1:8000/docs`).

---

## Choisir ou changer de fournisseur de génération

Tous les fournisseurs respectent le même contrat strict (`BaseLLMProvider`). Voir [.env.example](.env.example) pour la liste complète des variables :

| Valeur `VANTIQ_LLM_PROVIDER` | Usage | Variables clés |
| --- | --- | --- |
| `deterministic` | Synthèse locale gratuite, instantanée et 100 % sourcée (idéal démo / PC modeste) | Aucune |
| `ollama` | Inférence locale via serveur Ollama | `VANTIQ_OLLAMA_MODEL`, `VANTIQ_OLLAMA_BASE_URL` |
| `openai` | OpenAI Responses API (opt-in, facturé à l’usage) | `OPENAI_API_KEY`, `VANTIQ_OPENAI_MODEL` |
| `anthropic` | Anthropic Messages API (opt-in, facturé à l’usage) | `ANTHROPIC_API_KEY`, `VANTIQ_ANTHROPIC_MODEL` |
| `fake` | Provider strict pour tests unitaires sans réseau | Aucune |

> Les appels vers OpenAI ou Anthropic transmettent le contexte financier autorisé à un service externe. N’envoyez pas de données confidentielles sans validation de votre politique de confidentialité.

---

## Tests et qualité

```bash
# Backend (lint + tests unitaires et d'intégration)
.venv/bin/ruff check .
.venv/bin/python -m pytest --ignore=archive -p no:cacheprovider -q

# Frontend (tests Jest + vérification TypeScript + build Vite)
cd web && npm test && npm run build
```

---

## Limites actuelles

- **Données locales exclues de Git** : `data/` n’est pas distribué dans le dépôt public ; un clone propre nécessite de fournir les extractions attendues sous `data/processed/`.
- **Usage local uniquement** : l’API et l’interface n’incluent pas encore d’authentification ni de contrôle d’accès multi-utilisateurs ; ne pas exposer publiquement en l’état.
- **Revue humaine requise** : les contrôles mécaniques garantissent l’intégrité des montants et des citations, mais ne remplacent pas le jugement d’un analyste financier en comité d’investissement.
- **Pilote Ollama sur CPU** : les benchmarks locaux (`qwen3:4b-instruct`) montrent une latence élevée (~31–34 s) et un taux de rendu partiel ; le mode `deterministic` ou une API cloud reste préférable pour un usage interactif fluide.
