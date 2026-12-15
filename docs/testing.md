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

L’interface requiert Node.js 20.19 ou ultérieur (ou 22.12 et ultérieur) et npm. SolidJS est compilé avec Vite ; aucune dépendance de modèle ou de service distant n’est nécessaire pour construire l’interface.

```bash
cd web
npm install
npm run build
```

## Données locales

Les documents FILTISAC, les observations financières détaillées et les sorties de traitement sont conservés dans `data/`, exclu de Git. Les traitements du cas d’étude ne sont donc pas reproductibles depuis un clone propre sans fournir les fichiers locaux attendus.

Les principales étapes consomment des entrées distinctes :

- l’inventaire documentaire lit les PDF présents sous `data/raw/` ;
- la validation financière lit les observations normalisées sous `data/processed/` et vérifie le dictionnaire de données ;
- le moteur financier lit le CSV normalisé sous `data/processed/validation/` ;
- le chunker et Financial QA réutilisent les extractions, chunks et métriques produits par les traitements batch.

L’extraction OCR des pages PDF n’est pas un remplacement automatique de l’extraction et de la validation des observations financières.

## Commandes batch

Les commandes batch suivantes affichent les paramètres des traitements :

```bash
.venv/bin/python -m document_intelligence --help
.venv/bin/python scripts/validate_financial_data.py --help
.venv/bin/python -m financial_engine.financial_metrics --help
.venv/bin/python -m document_intelligence.chunker --help
.venv/bin/python -m financial_qa.qa_orchestrator --help
```

Les commandes de traitement écrivent leurs résultats dans `data/` par défaut. Vérifier les options et les fichiers d’entrée avant de lancer un traitement. L’API et l’interface fournissent un parcours interactif lorsque le corpus local est installé.

## Lancer l’API et l’interface

Un clone propre ne possède pas les sorties de traitement sous `data/`. Après installation et préparation du corpus local, lancer FastAPI sur l’interface de loopback :

```bash
.venv/bin/uvicorn vantiq_api.main:app --host 127.0.0.1 --port 8000
```

Dans un second terminal :

```bash
cd web
npm run dev
```

L’interface Vite relaie `/api` vers `127.0.0.1:8000`. L’API interactive se trouve sur `http://127.0.0.1:8000/docs`. Sans données valides, `/api/v1/health` indique `not_ready` et les requêtes de corpus répondent `503`.

Par défaut, `VANTIQ_LLM_PROVIDER=fake` : le provider de test ne rédige pas de réponse et les demandes answerable sont bloquées. Pour activer un provider réel, configurer celui-ci explicitement dans l’environnement du processus FastAPI. Ollama nécessite `VANTIQ_LLM_PROVIDER=ollama` et `VANTIQ_OLLAMA_MODEL`. OpenAI nécessite `VANTIQ_LLM_PROVIDER=openai` et `OPENAI_API_KEY` ; les appels sont payants et transmettent le contexte autorisé au fournisseur externe. Ne pas publier la clé ni utiliser de données confidentielles pour les essais.

## Tests

Les tests sont exécutés avec pytest. Ce groupe ciblé couvre les contrats de sortie et les diagnostics synthétiques sans lancer de benchmark Ollama :

```bash
.venv/bin/python -m pytest -p no:cacheprovider -q \
  financial_generation/tests/test_output_validation.py \
  tests/test_diagnose_ollama_references.py \
  tests/test_explicit_empty_allowlists.py \
  tests/test_reference_factorial.py
```

Les tests de l’API utilisent FastAPI `TestClient` et les fixtures synthétiques ; les tests du service exercant la chaîne question→réponse sont sous `vantiq_app/tests/` :

```bash
.venv/bin/python -m pytest -q vantiq_api/tests vantiq_app/tests \
  financial_generation/tests/test_openai_provider.py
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

Le dépôt public ne contient pas ces données. Deux tests d’intégration du corpus sont ignorés si le registre analytique local associé aux constats de trésorerie et de résultat est absent. Le test d’intégration Ollama est également ignoré par défaut et exige `VANTIQ_RUN_OLLAMA_INTEGRATION=1` ainsi qu’un service et un modèle déjà installés. Dans l’environnement de développement utilisé pour la dernière vérification, la suite hors archives a donné 288 tests réussis, 3 ignorés et aucun échec. Les fixtures synthétiques versionnées permettent d’exécuter les tests qui ne dépendent pas de ces ressources locales.

## Analyse statique

Ruff est configuré dans `ruff.toml` ; la limite de ligne est de 120 caractères.

```bash
.venv/bin/ruff check document_intelligence financial_engine financial_qa \
  financial_generation multilingual_v1 scripts tests vantiq_app vantiq_api
```

## Providers optionnels

`FakeProvider` est utilisé par défaut et ne fabrique aucune réponse. Ollama et OpenAI ne sont sélectionnés qu’avec une configuration explicite. Le modèle Ollama doit déjà être disponible localement ; VANTIQ ne le télécharge pas.

Variables reconnues : `VANTIQ_LLM_PROVIDER`, `VANTIQ_OLLAMA_MODEL`, `VANTIQ_OLLAMA_BASE_URL`, `VANTIQ_OLLAMA_TIMEOUT`, `VANTIQ_OLLAMA_TEMPERATURE`, `VANTIQ_OLLAMA_NUM_CTX`, `VANTIQ_OLLAMA_NUM_PREDICT` et `VANTIQ_OLLAMA_NUM_BATCH`.

Le provider Ollama peut être exercé par le pipeline Python lorsqu’il est explicitement configuré. Le benchmark local est une expérience distincte des tests unitaires et a montré une faible proportion de générations rendues ; ses résultats ne valident pas la qualité financière ou sémantique du modèle.

La configuration OpenAI accepte `VANTIQ_OPENAI_MODEL`, `VANTIQ_OPENAI_REASONING_EFFORT`, `VANTIQ_OPENAI_OUTPUT_VERBOSITY`, `VANTIQ_OPENAI_MAX_OUTPUT_TOKENS` et `VANTIQ_OPENAI_TIMEOUT`. `OPENAI_API_KEY` doit rester dans l’environnement du serveur. Le code envoie `store=false`, sans outil ni recherche externe ; ce paramètre ne désactive pas à lui seul les journaux de surveillance du fournisseur. L’application ne doit pas être exposée sur Internet sans authentification, autorisation par entreprise, contrôle de débit et revue de confidentialité.
