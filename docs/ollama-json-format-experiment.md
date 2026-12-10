# Diagnostic VANTIQ Phase 5.4.2 — format JSON Ollama

Date UTC : `2026-12-10T12:39:52+00:00`
Modèle demandé : `qwen3:4b-instruct`
Pré-vérification modèle local : `ok`
Empreinte SHA-256 des messages de prompt identiques : `6937d282b80d7018e56640014a913a23359b221b5d3271b4fbe533533f142306`

Le test utilise un prompt synthétique identique dans les six requêtes. Seul le champ `format` varie : `json` ou le schéma GenerationDraft importé de `ollama_provider.py`. Aucun texte généré ni corps HTTP n'est conservé dans ce rapport.

## Résumé descriptif

| Mode | Essais | Réponses HTTP | Erreurs transport | Erreurs HTTP | Rejets grammaire/format possibles | Erreurs grammaire schéma | JSON enveloppe invalide | JSON assistant invalide | Contrat invalide | Contrats valides | Durée moyenne (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| json | 3 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 3 | 14595.47 |
| schema | 3 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 3 | 10901.64 |

Trois essais par mode donnent uniquement des observations exploratoires. Ils ne suffisent pas pour conclure qu'un mode est supérieur ni pour estimer une performance statistique.

Un rejet HTTP 400/422 en mode schéma est étiqueté `grammar/format possible`; le corps HTTP est volontairement ignoré, donc la cause exacte n'est pas confirmée. Un contenu assistant non analysable en mode schéma compte aussi comme erreur de grammaire de sortie; son indicateur JSON reste invalide. Un JSON assistant valide qui échoue aux champs, types ou IDs est classé comme erreur de contrat.

## Détail des essais

| Mode | Répétition | HTTP | Réponse reçue | JSON enveloppe | JSON assistant | Contrat | Catégorie | Code sûr | Durée ms | Champs requis manquants | Champs/type invalides | IDs invalides |
|---|---:|---:|---|---|---|---|---|---|---:|---:|---:|---:|
| json | 1 | 200 | oui | oui | oui | oui | ok | — | 22270.52 | 0 | 0 | 0 |
| schema | 1 | 200 | oui | oui | oui | oui | ok | — | 10957.69 | 0 | 0 | 0 |
| schema | 2 | 200 | oui | oui | oui | oui | ok | — | 10807.49 | 0 | 0 | 0 |
| json | 2 | 200 | oui | oui | oui | oui | ok | — | 10558.09 | 0 | 0 | 0 |
| json | 3 | 200 | oui | oui | oui | oui | ok | — | 10957.81 | 0 | 0 | 0 |
| schema | 3 | 200 | oui | oui | oui | oui | ok | — | 10939.74 | 0 | 0 | 0 |

## Limites

- Les essais n'évaluent ni la justesse sémantique, ni la qualité bilingue, ni la fidélité financière.
- Les durées incluent le trajet local HTTP et la génération; aucun profil mémoire n'est collecté.
- Le contrôle du contrat vérifie la structure et le format des IDs. Il ne vérifie pas leur autorisation dans un FinancialContext, car aucun contexte réel n'est transmis.
- Les détails d'erreurs réseau, les corps de réponse et le texte brut du modèle ne sont ni affichés ni enregistrés.
