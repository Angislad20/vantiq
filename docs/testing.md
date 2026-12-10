# Installation, exécution et tests

## Environnement

VANTIQ requiert Python 3.12 ou ultérieur. Les dépendances Python sont listées dans `requirements.txt`. Les traitements PDF avec OCR nécessitent aussi Tesseract installé sur le système et ses données linguistiques (`fra` pour le français ; `eng` si l’anglais doit être reconnu par OCR).

```bash
python3 --version
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
tesseract --version
tesseract --list-langs
```

L’installation de Tesseract et de ses modèles dépend du système d’exploitation ; elle n’est pas effectuée par `pip` ni par VANTIQ.

## Données locales

Les documents FILTISAC, les observations financières détaillées et les sorties de traitement sont conservés dans `data/`, exclu de Git. Les traitements du cas d’étude ne sont donc pas reproductibles depuis un clone propre sans fournir les fichiers locaux attendus.

Les principales étapes consomment des entrées distinctes :

- l’inventaire documentaire lit les PDF présents sous `data/raw/` ;
- la validation financière lit les observations Phase 1 sous `data/processed/phase1/` et vérifie le dictionnaire de données ;
- le moteur financier lit le CSV normalisé sous `data/processed/validation/` ;
- le chunker et Financial QA réutilisent les extractions, chunks et métriques générés aux étapes précédentes.

L’extraction OCR des pages PDF n’est pas un remplacement automatique de l’extraction et de la validation des observations financières.

## Commandes batch

Les commandes suivantes affichent les paramètres des traitements ; elles ne constituent pas une application interactive :

```bash
.venv/bin/python -m document_intelligence --help
.venv/bin/python scripts/validate_financial_data.py --help
.venv/bin/python -m financial_engine.financial_metrics --help
.venv/bin/python -m document_intelligence.chunker --help
.venv/bin/python -m financial_qa.qa_orchestrator --help
```

Les commandes de traitement écrivent leurs résultats dans `data/` par défaut. Vérifier les options et les fichiers d’entrée avant de lancer un traitement. Financial QA expose un évaluateur à scénarios ; il n’existe pas de commande interactive unifiée pour poser des questions.

## Tests

Les tests sont exécutés avec pytest. Ce groupe ciblé couvre les contrats de sortie et les diagnostics synthétiques sans lancer de benchmark Ollama :

```bash
.venv/bin/python -m pytest -p no:cacheprovider -q \
  financial_generation/tests/test_output_validation.py \
  tests/test_diagnose_ollama_references.py \
  tests/test_explicit_empty_allowlists.py \
  tests/test_reference_factorial.py
```

Collecter les tests hors du dossier d’archives sans exécuter leurs corps :

```bash
.venv/bin/python -m pytest --collect-only --ignore=archive \
  -p no:cacheprovider -q
```

La suite complète requiert les données locales et les fixtures historiques attendues par certains tests :

```bash
.venv/bin/python -m pytest --ignore=archive -p no:cacheprovider -q
```

Le dépôt public ne contient pas ces données. En particulier, certains tests de non-régression accèdent à des fichiers sous `data/` et à un rapport de référence situé dans `archive/phase3_v1/`, répertoire exclu de Git. La collecte peut réussir sans que l’exécution complète soit possible dans un clone propre. Les fixtures synthétiques versionnées permettent d’exécuter les tests qui n’ont pas besoin de ce corpus.

## Analyse statique

Ruff est configuré dans `ruff.toml` ; la limite de ligne est de 120 caractères.

```bash
.venv/bin/ruff check document_intelligence financial_engine financial_qa \
  financial_generation multilingual_v1 scripts tests
```

## Provider local optionnel

`FakeProvider` est utilisé par défaut. Ollama n’est choisi qu’avec une configuration explicite. Le service et le modèle doivent déjà être installés localement ; VANTIQ ne télécharge pas de modèle.

Variables reconnues : `VANTIQ_LLM_PROVIDER`, `VANTIQ_OLLAMA_MODEL`, `VANTIQ_OLLAMA_BASE_URL`, `VANTIQ_OLLAMA_TIMEOUT`, `VANTIQ_OLLAMA_TEMPERATURE`, `VANTIQ_OLLAMA_NUM_CTX`, `VANTIQ_OLLAMA_NUM_PREDICT` et `VANTIQ_OLLAMA_NUM_BATCH`.

Le provider Ollama peut être exercé par le pipeline Python lorsqu’il est explicitement configuré. Le benchmark local est une expérience distincte des tests unitaires et a montré une faible proportion de générations rendues ; ses résultats ne valident pas la qualité financière ou sémantique du modèle.
