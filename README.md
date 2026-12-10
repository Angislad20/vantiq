# VANTIQ

### Analyse financière et intelligence documentaire

VANTIQ est un projet Python qui transforme des états financiers en données traçables, contrôles comptables, indicateurs calculés et réponses appuyées par des preuves. Le cas d’étude actuel porte sur FILTISAC CI et ses publications financières de 2022 à 2024.

## Fonctionnalités

- **Analyse financière déterministe** : calculs décimaux, unités et périodes explicites, statuts de qualité et provenance des observations.
- **Traitement documentaire** : inventaire PDF, extraction de texte, OCR français, segmentation structurelle et recherche BM25 avec index documentaires et analytiques séparés.
- **Financial QA** : classification des questions, routage des sources, assemblage des preuves, gestion des lacunes et des contradictions.
- **Prise en charge du français et de l’anglais** : détection linguistique, configuration OCR, terminologie financière et recherche interlingue.
- **Génération contrôlée** : contexte filtré, fournisseurs configurables, validation des preuves et des valeurs, citations et rendu déterministe. `FakeProvider` est utilisé par défaut ; Ollama est activé explicitement.
- **QuestionCoverage** : moteur déterministe isolé et jeu de référence synthétique, sans intégration au pipeline Financial QA.

## Architecture

| Composant | Rôle |
| --- | --- |
| `financial_engine/` | Calcul et analyse des indicateurs financiers à partir d’observations sourcées. |
| `document_intelligence/` | Ingestion PDF, OCR, segmentation, validation des métadonnées et recherche BM25. |
| `financial_qa/` | Classification, routage et construction des preuves pour les questions financières. |
| `multilingual_v1/` | Détection français/anglais, terminologie, OCR et adaptateurs de recherche. |
| `financial_generation/` | Préparation du contexte, fournisseurs, validations, citations et rendu des réponses. |
| `scripts/`, `tests/` | Outils reproductibles, tests et fixtures synthétiques. |

Les calculs et les validations restent déterministes. Un fournisseur peut proposer un brouillon ; VANTIQ vérifie les références et construit la réponse finale à partir des preuves autorisées.

## Installation

Python 3.12 ou ultérieur est requis. Le traitement des PDF nécessite aussi Tesseract OCR et les données linguistiques françaises.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Les PDF FILTISAC, les extractions financières et les résultats générés restent dans `data/`, qui n’est pas suivi par Git. Les pipelines correspondants nécessitent ces fichiers localement. Les fixtures synthétiques utilisées par les tests sont versionnées dans `tests/fixtures/` et `financial_generation/fixtures/`.

## Vérifications

Sans le corpus local, exécuter la suite qui utilise les fixtures :

```bash
.venv/bin/python -m pytest --ignore=archive --ignore=tests/test_vantiq_pipeline.py -q
.venv/bin/ruff check document_intelligence financial_engine financial_qa \
  financial_generation multilingual_v1 scripts tests
```

Avec les données FILTISAC locales, la suite complète inclut aussi les tests d’intégration :

```bash
.venv/bin/python -m pytest --ignore=archive -q
```

Les rapports techniques précisent les données utilisées et le périmètre de chaque vérification.

## Documentation

Consulter le [guide de documentation](docs/README.md) pour accéder à l’architecture, à la méthodologie financière et aux rapports techniques. La [vue d’ensemble](docs/project-overview.md) résume les composants actifs et leur état.

## État actuel

Le fournisseur Ollama est optionnel et reste au stade de pilote. Le moteur QuestionCoverage est isolé ; il ne détermine pas l’answerability de Financial QA et ne déclenche pas d’abstention dans le pipeline.
