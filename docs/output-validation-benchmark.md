# Phase 5.3 — benchmark de validation et rendu déterministe

## Périmètre

Le benchmark utilise 31 scénarios synthétiques versionnés dans
`financial_generation/fixtures/output_validation_scenarios.json`. Il exerce les contrôles d'identifiants, de preuve,
de provenance, de valeurs, de périodes, de langue déclarée et de citations, ainsi que le rendu déterministe.
Il n'évalue pas l'implication sémantique d'un vrai modèle et ne démontre pas une sécurité absolue contre un LLM réel.

## Résultats

| Indicateur | Résultat |
|---|---:|
| Scénarios conformes aux critères | 31/31 |
| Brouillons structurellement acceptés | 6/31 |
| Scénarios prévus valides acceptés | 100% |
| Taux de preuves valides sur cas attendus valides | 100% |
| Valeurs modifiées détectées | 100% |
| Citations inventées bloquées | 100% |
| Contradictions omises détectées | 100% |
| Lacunes omises détectées | 100% |
| Abstention sans appel provider | True |
| Valeurs financières non autorisées acceptées | 0 |
| Citations inventées acceptées | 0 |

Le benchmark utilise des objets de réponse prédéfinis et FakeProvider uniquement. La qualité sémantique
du FakeProvider, la qualité d'un vrai LLM, sa résistance aux injections, la latence et le coût sont
`NOT_MEASURED`. Une valeur de zéro sur les scénarios synthétiques n'est pas une garantie de sécurité absolue.

## Sorties reproductibles

- Résultats détaillés : `data/processed/financial_generation/phase5_3/phase5_3_benchmark_results.csv`
- Synthèse structurée : `data/processed/financial_generation/phase5_3/phase5_3_benchmark_summary.json`
- Fixture : `financial_generation/fixtures/output_validation_scenarios.json`
