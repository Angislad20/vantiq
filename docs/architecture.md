# Architecture

VANTIQ réunit des traitements documentaires, un moteur financier déterministe et une chaîne de Q&A fondée sur des preuves. Les composants sont des bibliothèques Python et des commandes batch ; le dépôt ne fournit ni service applicatif ni interface utilisateur.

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

`FakeProvider` est le choix par défaut. `OllamaProvider` peut être sélectionné explicitement ; il n’y a pas de fournisseur cloud ni de téléchargement automatique de modèle. Le provider propose un brouillon `GenerationDraft`, pas une réponse finale.

Les contrôles de génération vérifient les types de claims, les références de preuves, les valeurs autorisées, les signes, unités, périodes et la provenance disponible. Le `CitationRenderer` construit les citations depuis les preuves du contexte. Le `DeterministicRenderer` assemble la réponse et les valeurs autorisées ; il n’utilise pas le texte final brut du provider. Ces contrôles ne prouvent pas la fidélité sémantique d’une interprétation : une revue humaine peut rester nécessaire.

Le pilote `qwen3:4b-instruct` a traité 24 scénarios synthétiques ; sur 15 tentatives fournisseur, 14 réponses ont été rejetées et une seule génération a été rendue. Ce résultat permet de constater que le chemin local a été exercé, mais ne justifie pas un usage financier fiable.

## Composants isolés

- Les contrats et le résolveur d’abstention V2 existent, mais le pipeline principal continue d’utiliser son chemin V1. Financial QA ne produit pas encore l’autorisation explicite requise pour une abstention partielle.
- `QuestionCoverageEngine` est un moteur déterministe évalué sur un jeu synthétique. Il n’est pas appelé par Financial QA et ne décide pas l’answerability en production.
- `EvidenceConceptMapper` produit des relations concept-preuve latérales à partir des codes structurés. Il n’est pas branché à QuestionCoverage ou au pipeline ; certains liens restent `candidate` ou `unknown` faute de rôle suffisamment documenté.

## Limites de périmètre

Le dépôt ne contient pas d’API HTTP, de chatbot, d’interface graphique, de moteur de traduction actif, de base vectorielle ni de stockage de service. La génération existe comme pipeline Python à dépendances injectées, pas comme application prête à déployer.
