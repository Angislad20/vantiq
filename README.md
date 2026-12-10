# VANTIQ

VANTIQ est un logiciel Python d’analyse financière et documentaire. Il structure des observations issues de documents financiers, calcule des indicateurs de façon déterministe et prépare des réponses reliées à leurs preuves.

Le corpus de démonstration actuel porte sur les états financiers FILTISAC CI 2022–2024. Les documents et données détaillées ne sont pas distribués avec le dépôt.

## Fonctionnalités

- Ingestion de PDF, extraction de texte et OCR Tesseract, puis segmentation documentaire traçable.
- Recherche BM25 sur deux index distincts : documents sources et constats analytiques. Une variante hybride ajoute un signal lexical par n-grammes de caractères ; aucun embedding vectoriel n’est utilisé.
- Moteur financier Python déterministe, avec provenance, unités et statuts de qualité.
- Financial QA qui classe les questions, rassemble les preuves et conserve les lacunes et contradictions.
- Fondations bilingues français–anglais pour la détection linguistique, l’OCR et l’expansion contrôlée de la terminologie.
- Génération contrôlée : `FakeProvider` par défaut, Ollama local en option, validations de preuves et de valeurs, citations et rendu déterministe.

## Architecture

| Répertoire | Responsabilité |
| --- | --- |
| `document_intelligence/` | Ingestion PDF, OCR, segmentation et retrieval lexical. |
| `financial_engine/` | Calcul et analyse financière déterministes. |
| `financial_qa/` | Classification, routage des sources et construction de l’`EvidencePackage`. |
| `multilingual_v1/` | Détection français–anglais, terminologie et adaptateurs multilingues. |
| `financial_generation/` | `FinancialContext`, providers, validation, citations et rendu final. |
| `tests/`, `scripts/` | Fixtures, tests et commandes de traitement. |

Le flux et les limites de chaque composant sont décrits dans [l’architecture](docs/architecture.md). La [méthodologie financière](docs/financial-methodology.md) et le [dictionnaire de données](docs/data-dictionary.md) documentent les règles et les observations.

## Installation

Python 3.12 ou ultérieur est requis. L’OCR nécessite aussi Tesseract et les données linguistiques installées sur le système, notamment `fra` pour le français.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

## Utilisation

Les traitements sont des modules et commandes batch ; le dépôt ne fournit pas d’application unifiée, d’API HTTP ou d’interface graphique. Après avoir fourni les fichiers d’entrée attendus sous `data/`, les étapes principales sont :

```bash
.venv/bin/python -m document_intelligence
.venv/bin/python scripts/validate_financial_data.py
.venv/bin/python -m financial_engine.financial_metrics
.venv/bin/python -m document_intelligence.chunker
.venv/bin/python -m financial_qa.qa_orchestrator
```

Ces commandes écrivent leurs sorties locales sous `data/`. Les options et chemins peuvent être consultés avec `--help`. Les observations financières doivent être fournies au préalable : l’ingestion documentaire extrait du texte et des pages OCR, mais ne transforme pas à elle seule les tableaux PDF en observations validées. L’évaluation Financial QA utilise des scénarios définis dans le code ; elle n’offre pas une session de questions interactive.

## Tests

Les commandes, fixtures, dépendances locales et limites de reproductibilité sont décrites dans [docs/testing.md](docs/testing.md).

## Limites actuelles

- `data/` est exclu de Git ; un clone public ne contient pas le corpus FILTISAC ni les sorties locales.
- Ollama reste un pilote : le benchmark local a produit une seule réponse rendue sur 24 scénarios synthétiques. Cela ne valide ni sa qualité financière ni sa fidélité sémantique.
- Les contrats d’abstention V2, QuestionCoverage et Typed Evidence Mapping sont présents en composants isolés ; ils ne déterminent pas les décisions du pipeline Financial QA principal.
- Il n’y a actuellement ni Qdrant, ni recherche par embeddings, ni moteur de traduction actif.
- Les contrôles mécaniques et la provenance ne remplacent pas une revue humaine de la fidélité sémantique.
