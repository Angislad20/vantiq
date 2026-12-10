# Phase 5.2 — benchmark de contextes et du FakeProvider

## Périmètre

Le benchmark utilise 24 scénarios synthétiques versionnés dans
`financial_generation/fixtures/context_generation_scenarios.json`. Il vérifie la construction, le filtrage, le budget,
les références de valeurs, les langues, les contradictions/lacunes et la validation structurelle via FakeProvider.
**Il ne mesure ni la qualité sémantique d'un LLM réel, ni la résistance d'un modèle réel aux injections.**

## Résultats

| Indicateur | Résultat |
|---|---:|
| Contextes construits | 24/24 |
| Value mapping | 24/24 |
| Contradictions | 2/2 |
| Lacunes | 4/4 |
| Budget policy | 24/24 |
| Langue de réponse | 24/24 |
| Abstention sans provider | 2/2 |
| Drafts FakeProvider valides | 21/21 |
| Valeurs financières non autorisées acceptées | 0 |
| Scénarios conformes à leurs critères vérifiables | 24/24 |

La qualité sémantique du FakeProvider et d'un LLM réel est `NOT_MEASURED`. Les brouillons sont prédéfinis;
leur acceptation démontre seulement le flux et les contrôles mécaniques.

## Fichiers

- Résultats détaillés : `data/processed/financial_generation/phase5_2/phase5_2_benchmark_results.csv`
- Synthèse structurée : `data/processed/financial_generation/phase5_2/phase5_2_benchmark_summary.json`
- Fixture : `financial_generation/fixtures/context_generation_scenarios.json`
