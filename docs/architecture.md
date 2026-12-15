# Architecture

VANTIQ réunit des traitements documentaires, un moteur financier déterministe, une chaîne de Q&A fondée sur les preuves, une API FastAPI et une interface analyste SolidJS. Le modèle de langage ne devient pas la source de vérité financière : le code contrôle son brouillon et rend la réponse finale à partir des claims acceptées.

## Flux principal

```text
PDF et données structurées locales
        ├──► Extraction de texte / OCR ─► pages ─► chunks ─► index documentaire
        └──► observations financières validées ─► moteur financier ─► métriques
                                                    │                    │
                      question ─► classification et routage ◄────────────┘
                                      │
                                      ▼
                         EvidencePackage (QA)
                                      │
                         FinancialContext filtré
                                      │
                         fournisseur configuré
                                      │
                  validations ─► citations ─► rendu déterministe
                                      │
                         API FastAPI ─► interface SolidJS
```

Les documents et données du cas FILTISAC restent locaux sous `data/`, exclu de Git. L’ingestion PDF extrait du texte et des pages OCR ; la transformation des tableaux PDF en observations financières validées n’est pas entièrement automatisée par ce flux documentaire.

## Documents et recherche

`document_intelligence/` gère l’inventaire des PDF, l’extraction native avec PyMuPDF, l’OCR avec Tesseract et le découpage des pages en unités documentaires traçables. Les langues OCR disponibles dépendent des données Tesseract installées. La détection de langue est une métadonnée distincte du modèle OCR utilisé.

Le retriever BM25 maintient deux index séparés : `primary_document` pour les passages des documents sources et `analytical_finding` pour les constats analytiques. Une variante combine BM25 et n-grammes de caractères ; cette recherche hybride reste lexicale. Il n’y a ni embeddings vectoriels ni Qdrant.

Les artefacts sont stockés comme fichiers — notamment CSV et JSONL — dans `data/processed/`. Aucun stockage documentaire ou base de données de service n’est configuré.

## Moteur financier

`financial_engine/` charge les observations financières normalisées depuis un CSV. Il calcule les indicateurs avec une arithmétique décimale et conserve périodes, unités, provenance et statuts de qualité (`reliable`, `conditional`, `unavailable`, `excluded`). Il ne lit pas directement les PDF pour recalculer les observations et ne remplace pas les contrôles de données en amont.

Les règles comptables, les formules et les réserves analytiques sont détaillées dans [Méthodologie financière](financial-methodology.md). Les champs d’observation sont définis dans le [Dictionnaire de données](data-dictionary.md), également vérifié par le script de validation.

## Financial QA

`FinancialQAOrchestrator` classe une question, choisit les sources et rassemble observations, métriques, passages primaires, constats analytiques, lacunes et contradictions dans un `EvidencePackage`. Il détermine l’answerability de façon déterministe. Cette couche n’utilise pas de LLM.

L’adaptateur multilingue détecte le français ou l’anglais à partir d’indices lexicaux et peut enrichir une requête avec des termes du glossaire contrôlé. Il conserve la question originale et les langues des preuves. Il ne traduit pas automatiquement des phrases et ne résout pas les ambiguïtés entre référentiels comptables.

## Génération et validation

`ContextBuilder` projette un `EvidencePackage` ou un résultat QA multilingue vers un `FinancialContext` compact : preuves autorisées, références de valeurs, langues, lacunes, contradictions et budget de contexte. Il ne calcule pas de métriques.

`FakeProvider` est sélectionné par défaut et ne fournit pas de brouillon de démonstration : une requête answerable est donc bloquée tant qu’un provider génératif n’est pas explicitement configuré. `OllamaProvider` et `OpenAIProvider` implémentent la même interface et peuvent être sélectionnés par configuration. Les clés d’API restent dans l’environnement du serveur. Aucun provider n’est activé implicitement ni ne télécharge de modèle. Chaque provider ne reçoit que le `FinancialContext` autorisé et propose un brouillon `GenerationDraft`, jamais une réponse finale.

Les contrôles de génération vérifient les types de claims, les références de preuves, les valeurs autorisées, les signes, unités, périodes et la provenance disponible. Le `CitationRenderer` construit les citations depuis les preuves du contexte. Le `DeterministicRenderer` assemble la réponse et les valeurs autorisées ; il n’utilise pas le texte final brut du provider. Ces contrôles ne prouvent pas la fidélité sémantique d’une interprétation : une revue humaine peut rester nécessaire.

Le benchmark CPU local du 11 décembre 2026 a traité 24 scénarios synthétiques avec `qwen3:4b-instruct` : 20 appels fournisseur, 9 réponses valides selon le contrat, 11 rejetées et 7 réponses finales rendues. Deux autres brouillons ont été bloqués avant rendu ; le scénario au-delà du budget et les abstentions déterministes n'ont pas appelé le fournisseur. La génération valide a pris en moyenne environ 34 secondes. Ce test montre que le chemin local fonctionne techniquement, mais sa qualité et sa latence ne conviennent pas à un usage analyste.

`vantiq_app/` orchestre le parcours de la question : détection de langue, adaptateur Financial QA, construction du contexte, provider configuré, contrôles, citations déterministes et réponse finale. `vantiq_api/` expose la liste des sociétés, les indicateurs et la route de questions sous `/api/v1/`. Les fonctions de route sont synchrones afin que FastAPI exécute les appels de modèle bloquants dans son pool de threads. `web/` consomme ces routes, affiche les statuts de validation et associe les citations aux extraits de preuve.

## Composants isolés

- Les contrats et le résolveur d’abstention V2 existent, mais le pipeline principal continue d’utiliser son chemin V1. Financial QA ne produit pas encore l’autorisation explicite requise pour une abstention partielle.
- `QuestionCoverageEngine` est un moteur déterministe évalué sur un jeu synthétique. Il n’est pas appelé par Financial QA et ne décide pas l’answerability en production.
- `EvidenceConceptMapper` produit des relations concept-preuve latérales à partir des codes structurés. Il n’est pas branché à QuestionCoverage ou au pipeline ; certains liens restent `candidate` ou `unknown` faute de rôle suffisamment documenté.

## Limites de périmètre

L’interface et l’API sont locales et sans authentification ni contrôle d’accès. Elles ne sont pas prêtes à être exposées sur un réseau public. L’intégration OpenAI est optionnelle, facturée par l’API et transmet le contexte autorisé au fournisseur distant. `store=false` est envoyé, mais cela ne désactive pas les journaux d’abus configurés par le fournisseur. Les données sensibles ne doivent pas être transmises sans validation préalable des exigences de confidentialité. Il n’y a ni moteur de traduction actif, ni base vectorielle, ni stockage applicatif serveur.
