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

Par défaut dans les tests, `VANTIQ_LLM_PROVIDER=fake` : le provider de test ne rédige pas de réponse et les demandes answerable sont bloquées. Pour un usage local instantané sans coût API, utiliser `VANTIQ_LLM_PROVIDER=deterministic`. Pour activer un fournisseur cloud, configurer explicitement `VANTIQ_LLM_PROVIDER=openai` (avec `OPENAI_API_KEY`) ou `VANTIQ_LLM_PROVIDER=anthropic` (avec `ANTHROPIC_API_KEY`) dans l’environnement du processus serveur. Ne pas publier de clé API ni utiliser de données confidentielles sans revue de confidentialité.

## Tests

Les tests backend sont exécutés avec pytest :

```bash
.venv/bin/python -m pytest -p no:cacheprovider -q \
  financial_generation/tests/test_output_validation.py \
  financial_generation/tests/test_openai_provider.py \
  financial_generation/tests/test_anthropic_and_deterministic_providers.py \
  vantiq_api/tests vantiq_app/tests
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

Le dépôt public ne contient pas ces données. Les tests nécessitant le corpus local sont ignorés automatiquement si `data/` est absent, permettant au pipeline CI/CD d’exécuter l’ensemble des tests synthétiques et de contrats sans dépendance locale.

## Analyse statique

Ruff est configuré dans `ruff.toml` ; la limite de ligne est de 120 caractères.

```bash
.venv/bin/ruff check .
```

## Providers optionnels

`FakeProvider` est utilisé par défaut dans les tests unitaires. `DeterministicProvider`, `OpenAIProvider` et `AnthropicProvider` sont sélectionnables via `VANTIQ_LLM_PROVIDER`.

- **OpenAI** : `OPENAI_API_KEY`, `VANTIQ_OPENAI_MODEL`, `VANTIQ_OPENAI_REASONING_EFFORT`, `VANTIQ_OPENAI_OUTPUT_VERBOSITY`, `VANTIQ_OPENAI_MAX_OUTPUT_TOKENS`, `VANTIQ_OPENAI_TIMEOUT`.
- **Anthropic** : `ANTHROPIC_API_KEY`, `VANTIQ_ANTHROPIC_MODEL`, `VANTIQ_ANTHROPIC_MAX_OUTPUT_TOKENS`, `VANTIQ_ANTHROPIC_TIMEOUT`.

Les clés doivent rester dans l’environnement du serveur et ne jamais être versionnées. L’application ne doit pas être exposée sur Internet sans authentification, autorisation par entreprise, contrôle de débit et revue de confidentialité.
