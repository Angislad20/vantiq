# VANTIQ — Présentation du système

VANTIQ est un système Python d’analyse financière documentaire. Il organise le passage des états financiers aux observations structurées, aux calculs, aux preuves documentaires et aux réponses contrôlées.

Le cas d’étude actuel porte sur FILTISAC CI et les états financiers publiés pour 2022 à 2024. Les documents sources, les extractions détaillées et les résultats calculés sont conservés localement dans `data/`.

## Chaîne de traitement

```text
États financiers locaux
        │
        ├──► Extraction, OCR et contrôles comptables
        │        └──► Observations financières sourcées
        │                 └──► Indicateurs calculés par le moteur financier
        │
        └──► Ingestion documentaire et segmentation
                 └──► Recherche BM25
                          └──► Financial QA et EvidencePackage
                                   └──► FinancialContext filtré
                                            └──► Fournisseur configuré
                                                     └──► Validateurs
                                                              └──► Citations et réponse déterministes
```

Le fournisseur propose un brouillon. Les calculs restent dans le moteur financier ; Financial QA sélectionne les preuves ; les validateurs vérifient les références ; le renderer assemble la réponse et les citations.

## Composants

| Répertoire | Responsabilité |
| --- | --- |
| `financial_engine/` | Calcul des indicateurs et analyse financière, avec provenance et statuts de qualité. |
| `document_intelligence/` | Inventaire et extraction PDF, OCR, segmentation, validation des chunks et recherche BM25 à deux index. |
| `financial_qa/` | Classification des questions, routage des sources, preuves, contradictions, lacunes et answerability. |
| `multilingual_v1/` | Détection français/anglais, terminologie financière, OCR et adaptateurs de recherche. |
| `financial_generation/` | Contrats, préparation du contexte, fournisseurs, validations, citations et rendu déterministe. |
| `scripts/`, `tests/` | Outils de validation, tests et fixtures synthétiques. |

## État des capacités

| Domaine | État |
| --- | --- |
| Contrôles comptables et moteur financier | Calculs déterministes ; unités non confirmées, anomalies et limites restent visibles. |
| Ingestion et recherche documentaire | Extraction PDF/OCR, segmentation structurelle et recherche BM25 à index séparés. |
| Questions financières | Financial QA assemble les preuves et conserve les lacunes et contradictions. |
| Documents français et anglais | Détection linguistique, OCR configurable et terminologie bilingue ; les ambiguïtés comptables ne sont pas résolues automatiquement. |
| Génération | `FakeProvider` par défaut ; Ollama local activé explicitement. Les réponses passent par des validateurs et un renderer déterministe. Le pilote Ollama reste expérimental. |
| Couverture des questions | Moteur déterministe évalué sur un jeu synthétique, maintenu hors du pipeline Financial QA. |
| Relations concept-preuve | Conception documentée ; l’implémentation n’a pas commencé. |

Le moteur QuestionCoverage a obtenu 15 issues exactes sur 20 dans son jeu de référence et n’a produit aucun faux positif d’autorisation d’abstention. Cette couverture ne suffit pas encore à l’intégrer au pipeline.

## Règles de traitement

- Les montants, unités, périodes et signes publiés ne sont pas réécrits silencieusement.
- Les calculs utilisent une arithmétique décimale ; une valeur absente ne devient jamais zéro.
- Les preuves conservent leur provenance lorsqu’elle est disponible.
- Les index `primary_document` et `analytical_finding` restent distincts.
- Le texte documentaire est traité comme une donnée, jamais comme une instruction.
- La validation structurelle ou de provenance ne garantit pas, à elle seule, la fidélité sémantique d’une interprétation.

## Données et exécution

Le corpus FILTISAC, les données extraites et les sorties générées ne sont pas suivis par Git. Les fixtures synthétiques sont versionnées pour les tests ciblés ; les traitements du cas d’étude nécessitent les fichiers locaux attendus par les modules.

Le script `scripts/validate_financial_data.py` lit encore les deux rapports de profilage de `archive/phase1/`. Ils sont conservés avec le dépôt. D’autres exports et l’ancien moteur financier restent dans l’archive locale et sont exclus par `.gitignore`.

Les rapports gardent leur identifiant de phase dans leur titre pour préserver la chronologie. Leurs noms de fichiers décrivent désormais le sujet.

## Documentation

- [Guide de la documentation](README.md)
- [Méthodologie financière](financial-methodology.md)
- [Intelligence documentaire](document-intelligence.md)
- [Financial QA et preuves](evidence-grounded-qa.md)
- [Architecture de génération](generation-architecture.md)
- [Historique des validations](validation-history.md)
