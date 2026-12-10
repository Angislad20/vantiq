# VANTIQ — Phase 5.4.1 : rapport de tests

## Résultats exécutés

| Vérification | Commande | Résultat |
|---|---|---|
| Suite active complète, archive exclue | `.venv/bin/python -m pytest --ignore=archive -q` | **166 passés, 0 échoué, 1 ignoré** |
| Ruff sur les packages et tests actifs | `.venv/bin/ruff check document_intelligence financial_qa financial_engine multilingual_v1 scripts tests financial_generation` | **Réussi — aucun diagnostic** |
| Tests ciblés Phase 5.4.1 | `.venv/bin/python -m pytest financial_generation/tests/test_ollama_provider.py financial_generation/tests/test_ollama_contract.py -q` | **34 passés, 1 ignoré** |
| Benchmark Ollama complet | Non lancé | Conforme à la consigne; aucun modèle n'a été appelé. |

Le test ignoré est le test d'intégration réel conditionné par `VANTIQ_RUN_OLLAMA_INTEGRATION=1`. Il n'a pas été activé. Les tests provider utilisent uniquement des transports simulés.

## Couverture ciblée ajoutée

Les tests vérifient :

- JSON de draft invalide et champ obligatoire absent, avec catégorie et champ précis;
- claim sans preuve, type de claim invalide, ID mal formé et champ de mauvais type;
- claim `calculated_metric` sans référence métrique;
- références de contradiction, limitation et lacune syntaxiquement valides mais absentes de l'allow-list;
- drafts FR et EN;
- abstention `not_answerable` sans appel fournisseur;
- absence de prompt et de texte brut dans les logs;
- diagnostics détaillés non restitués dans la réponse finale utilisateur;
- compteurs de tentatives/réponses/rejets, séparation des durées, exclusion des latences nulles, et distinction des erreurs de fenêtre/budget;
- conformité du schéma d'ID au format utilisé dans les contrats.

## Résultat du test des compteurs

Le test synthétique de `_summarize()` utilise quatre scénarios :

| Compteur | Résultat vérifié |
|---|---:|
| Tentatives `/api/chat` | 4 |
| Réponses reçues | 3 |
| Réponses valides avant validation finale | 1 |
| Réponses rejetées | 2 |
| Échecs provider | 2 |
| Abstentions | 1 |
| Générations rendues | 1 |
| Erreurs fenêtre Ollama | 1 |
| Latences provider positives retenues — succès | 1 (20 ms) |
| Latences provider positives retenues — échecs | 1 (7 ms) |

La latence nulle associée à l'erreur de fenêtre n'est pas comptée comme appel réussi mesuré. Ces chiffres sont uniquement ceux du test synthétique des compteurs, pas les résultats d'un benchmark LLM.

## Intégrité et limites de validation

SHA-256 comparés avant/après pour **35 fichiers de `data/` : 35 identiques, 0 différence, 0 non vérifié**. Les PDF, CSV, JSONL, rapports et données de benchmark existants sont restés intacts.

Aucun benchmark complet du modèle local n'a été lancé. En conséquence, ce rapport ne donne aucune mesure de latence réelle Ollama, mémoire, qualité bilingue ou résistance d'un modèle réel aux injections. La conformité sémantique des réponses doit rester soumise à revue humaine.
