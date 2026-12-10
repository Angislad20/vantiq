# Guide de la documentation

Ce guide regroupe les documents par sujet. Les rapports détaillent les décisions prises, les vérifications exécutées et les limites constatées.

## Vue d’ensemble et données financières

- [Présentation du système](project-overview.md)
- [Méthodologie financière](financial-methodology.md)
- [Dictionnaire des données](data-dictionary.md)
- [Historique des validations](validation-history.md)

## Documents et recherche

- [Ingestion et extraction documentaire](document-intelligence.md)
- [Segmentation des documents](document-chunking.md)
- [Évaluation de la recherche BM25](retrieval-evaluation.md)
- [Financial QA et preuves](evidence-grounded-qa.md)
- [Documents français et anglais](multilingual-document-intelligence.md)
- [Audit des fondations multilingues](multilingual-foundations-audit.md)

## Génération contrôlée

- [Architecture de génération](generation-architecture.md)
- [Contrats et fournisseur de test](generation-provider-foundation.md)
- [Construction du contexte et prompts](context-builder-and-prompts.md)
- [Benchmark de construction du contexte](context-generation-benchmark.md)
- [Validation et rendu déterministe](output-validation-and-rendering.md)
- [Benchmark de validation des réponses](output-validation-benchmark.md)
- [Pilote Ollama local](local-ollama-pilot.md)
- [État du benchmark Ollama](local-ollama-benchmark.md)

## Références et couverture des questions

- [Diagnostic du contrat Ollama](ollama-contract-diagnostics.md) · [rapport de tests](ollama-contract-test-report.md)
- [Format JSON d’Ollama](ollama-json-format-experiment.md)
- [Diagnostic des références générées](generated-reference-diagnostics.md)
- [Sérialisation explicite des autorisations](explicit-allowlist-experiment.md)
- [Robustesse des références](reference-robustness-experiment.md)
- [Diagnostic des comportements d’abstention](abstention-behavior-diagnostics.md)
- [Conception de l’abstention structurée](structured-abstention-design.md)
- [Implémentation du contrat d’abstention V2](structured-abstention-v2-implementation.md)
- [Éligibilité à l’abstention partielle](partial-abstention-eligibility.md)
- [Jeu de référence QuestionCoverage](question-coverage-reference-dataset.md) · [rapport du jeu](question-coverage-dataset-report.md)
- [Moteur QuestionCoverage isolé](question-coverage-engine-report.md)
- [Conception du Typed Evidence Mapping](typed-evidence-mapping-design.md) · [rapport d’audit](typed-evidence-mapping-audit.md)

## Données du dépôt

Les PDF, extractions financières détaillées et sorties générées restent dans le répertoire local `data/`. Les tests et benchmarks utilisent des fixtures synthétiques versionnées lorsqu’elles sont disponibles. L’archive locale conserve aussi des fichiers de travail historiques qui ne sont pas nécessaires au fonctionnement courant.
