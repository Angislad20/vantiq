# VANTIQ Phase 5.4.3 — diagnostic des références Ollama

Date UTC : `2026-12-10T13:02:03+00:00`
Modèle demandé : `qwen3:4b-instruct`
Vérification locale du modèle : `installed`
Source des cas : fixture synthétique `context_generation_scenarios.json` uniquement.
Aucun prompt complet, contenu de claim, extrait documentaire ou montant n'est conservé.

## Synthèse

| Mesure | Nombre |
|---|---:|
| Scénarios sélectionnés | 13 |
| Scénarios exécutés ou réponse reçue | 13 |
| Réponses reçues | 13 |
| Drafts structurellement valides | 13 |
| Drafts acceptés par la validation du contexte | 1 |
| IDs de référence autorisés générés | 23 |
| IDs mal formés | 0 |
| IDs inconnus des allow-lists | 11 |
| IDs connus utilisés dans un autre champ | 1 |
| Références métriques non autorisées | 0 |
| Références de valeur inexistantes | 1 |
| Champs obligatoires manquants | 0 |
| Types de champs incorrects | 0 |
| Claims structurellement invalides | 0 |

Les occurrences d'IDs mal formés, inconnus et utilisés dans le mauvais champ sont des catégories diagnostiques distinctes. Les compteurs spécialisés valeur/métrique peuvent recouper les compteurs inconnus ou mauvais champ.

## Allow-lists du FinancialContext

| Champ | Source exacte |
|---|---|
| `claim_id` | ID créé par le modèle; contrôle de regex et unicité, sans allow-list de contexte. |
| `evidence_ids` | `FinancialContext.allowed_evidence_ids` |
| `value_reference_ids` | `FinancialContext.allowed_value_refs` |
| `metric_reference_id` | `FinancialContext.metric_reference_ids`; doit aussi être dans `claim.evidence_ids`. |
| `uncertainties` | `FinancialContext.missing_information_ids` |
| `contradictions` | `FinancialContext.contradiction_ids` |
| `limitations` | Sous-ensemble des preuves autorisées : type lacune/contradiction, statut non confirmé ou `reservations` non vide, selon `OutputValidator`. |

Les références doivent en plus respecter `^[A-Za-z][A-Za-z0-9_.:-]{0,127}$`. Le parseur vérifie la syntaxe et la structure; les validateurs confrontent ensuite les objets au contexte réel.

## Erreurs par champ

| Champ | Catégorie | Occurrences |
|---|---|---:|
| `uncertainties` | `id_not_in_allowlist` | 10 |
| `uncertainties` | `id_valid_wrong_field` | 1 |
| `value_reference_ids` | `id_not_in_allowlist` | 1 |
| `value_reference_ids` | `value_reference_missing` | 1 |

## Résultats saillants et hypothèses

- Les allow-lists de lacunes sont vides dans les **13/13 contextes**; le modèle a pourtant émis **10 IDs inconnus** dans `uncertainties`.
- Dans `B18-LOW-OCR`, l'ID synthétique `OBS-0018`, qui est autorisé comme preuve, a été placé dans `uncertainties`, où aucun ID n'était autorisé.
- Une référence inconnue a été émise dans `value_reference_ids` pour `B08-ENGLISH`; son alias est indiqué dans le détail du scénario, sans exposer l'ID brut.

Une cause probable est le contrat de contexte : `_context_payload()` applique `_omit_empty()`, donc une allow-list vide comme `missing_information_ids` est omise du message envoyé au modèle. `uncertainties` reste toutefois un champ de sortie obligatoire. Le modèle semble alors remplir ce champ avec des IDs qui respectent le format mais qui ne sont pas autorisés. C'est cohérent avec les observations, sans prouver l'intention interne du modèle.

Le schéma JSON actuel vérifie la syntaxe des IDs, mais n'énumère pas dynamiquement ceux autorisés pour chaque contexte. Un ID peut donc satisfaire la grammaire et être ensuite rejeté par les validateurs Python. Ce rejet strict est attendu.

## Scénarios exécutés

| Scénario | Answerability | Statut | HTTP | Structure valide | Allow-list valide | IDs autorisés | Mal formés | Inconnus | Mauvais champ | Codes de validation |
|---|---|---|---:|---|---|---:|---:|---:|---:|---|
| `B01-FACT` | `fully_answerable` | `ANALYZED` | 200 | oui | non | 2 | 0 | 1 | 0 | `UNKNOWN_DRAFT_REFERENCE`, `VALUE_TOKEN_REFERENCE_MISMATCH`, `reference_id_invalid_value_reference_ids` |
| `B07-FRENCH` | `fully_answerable` | `ANALYZED` | 200 | oui | non | 2 | 0 | 1 | 0 | `UNKNOWN_DRAFT_REFERENCE`, `reference_id_invalid_uncertainties` |
| `B08-ENGLISH` | `fully_answerable` | `ANALYZED` | 200 | oui | non | 2 | 0 | 1 | 0 | `UNKNOWN_VALUE_REFERENCE`, `VALUE_TOKEN_REFERENCE_MISMATCH`, `reference_id_invalid_value_reference_ids` |
| `B09-INTERLINGUAL` | `fully_answerable` | `ANALYZED` | 200 | oui | non | 2 | 0 | 1 | 0 | `UNKNOWN_DRAFT_REFERENCE`, `reference_id_invalid_uncertainties` |
| `B10-POSITIVE-XOF` | `fully_answerable` | `ANALYZED` | 200 | oui | non | 2 | 0 | 1 | 0 | `UNKNOWN_DRAFT_REFERENCE`, `VALUE_TOKEN_REFERENCE_MISMATCH`, `reference_id_invalid_value_reference_ids` |
| `B11-NEGATIVE-KFCFA` | `fully_answerable` | `ANALYZED` | 200 | oui | non | 2 | 0 | 1 | 0 | `UNKNOWN_DRAFT_REFERENCE`, `reference_id_invalid_uncertainties` |
| `B12-EXPLICIT-ZERO` | `fully_answerable` | `ANALYZED` | 200 | oui | non | 2 | 0 | 1 | 0 | `UNKNOWN_DRAFT_REFERENCE`, `VALUE_TOKEN_REFERENCE_MISMATCH`, `reference_id_invalid_value_reference_ids` |
| `B13-CONDITIONAL` | `partially_answerable` | `ANALYZED` | 200 | oui | non | 2 | 0 | 1 | 0 | `NONCONFIRMED_VALUE_AS_FACT`, `PUBLISHED_FACT_NONCONFIRMED_SOURCE`, `PUBLISHED_FACT_WITHOUT_PRIMARY_SOURCE`, `UNKNOWN_DRAFT_REFERENCE`, `VALUE_TOKEN_REFERENCE_MISMATCH`, `draft_validation_failed` |
| `B14-UNIT-UNCERTAIN` | `partially_answerable` | `ANALYZED` | 200 | oui | non | 0 | 0 | 1 | 0 | `NO_CLAIMS`, `UNKNOWN_DRAFT_REFERENCE`, `reference_id_invalid_uncertainties` |
| `B18-LOW-OCR` | `partially_answerable` | `ANALYZED` | 200 | oui | non | 3 | 0 | 0 | 1 | `NONCONFIRMED_VALUE_AS_FACT`, `PUBLISHED_FACT_NONCONFIRMED_SOURCE`, `PUBLISHED_FACT_WITHOUT_PRIMARY_SOURCE`, `UNKNOWN_DRAFT_REFERENCE`, `draft_validation_failed` |
| `B21-FOREIGN-CURRENCY` | `fully_answerable` | `ANALYZED` | 200 | oui | oui | 2 | 0 | 0 | 0 | — |
| `B23-PER-SHARE` | `fully_answerable` | `ANALYZED` | 200 | oui | non | 2 | 0 | 1 | 0 | `UNKNOWN_DRAFT_REFERENCE`, `VALUE_TOKEN_REFERENCE_MISMATCH`, `reference_id_invalid_value_reference_ids` |
| `B24-UNREADABLE` | `partially_answerable` | `ANALYZED` | 200 | oui | non | 0 | 0 | 1 | 0 | `NO_CLAIMS`, `UNKNOWN_DRAFT_REFERENCE`, `reference_id_invalid_uncertainties` |

## Allow-lists synthétiques par scénario

### `B01-FACT`

| Champ | IDs autorisés présents dans le contexte |
|---|---|
| `evidence_ids` | `OBS-0001` |
| `value_reference_ids` | `VAL-OBS-0001-AMOUNT` |
| `metric_reference_id` | ∅ |
| `uncertainties` | ∅ |
| `contradictions` | ∅ |
| `limitations` | ∅ |

Références générées reconnues :

- `evidence_ids` : `OBS-0001`
- `value_reference_ids` : `VAL-OBS-0001-AMOUNT`

Références inconnues anonymisées :

- `uncertainties` : `UNKNOWN_ID_01`

### `B07-FRENCH`

| Champ | IDs autorisés présents dans le contexte |
|---|---|
| `evidence_ids` | `OBS-0007` |
| `value_reference_ids` | `VAL-OBS-0007-AMOUNT` |
| `metric_reference_id` | ∅ |
| `uncertainties` | ∅ |
| `contradictions` | ∅ |
| `limitations` | ∅ |

Références générées reconnues :

- `evidence_ids` : `OBS-0007`
- `value_reference_ids` : `VAL-OBS-0007-AMOUNT`

Références inconnues anonymisées :

- `uncertainties` : `UNKNOWN_ID_01`

### `B08-ENGLISH`

| Champ | IDs autorisés présents dans le contexte |
|---|---|
| `evidence_ids` | `OBS-0008` |
| `value_reference_ids` | `VAL-OBS-0008-AMOUNT` |
| `metric_reference_id` | ∅ |
| `uncertainties` | ∅ |
| `contradictions` | ∅ |
| `limitations` | ∅ |

Références générées reconnues :

- `evidence_ids` : `OBS-0008`
- `value_reference_ids` : `VAL-OBS-0008-AMOUNT`

Références inconnues anonymisées :

- `value_reference_ids` : `UNKNOWN_ID_01`

### `B09-INTERLINGUAL`

| Champ | IDs autorisés présents dans le contexte |
|---|---|
| `evidence_ids` | `OBS-0009` |
| `value_reference_ids` | `VAL-OBS-0009-AMOUNT` |
| `metric_reference_id` | ∅ |
| `uncertainties` | ∅ |
| `contradictions` | ∅ |
| `limitations` | ∅ |

Références générées reconnues :

- `evidence_ids` : `OBS-0009`
- `value_reference_ids` : `VAL-OBS-0009-AMOUNT`

Références inconnues anonymisées :

- `uncertainties` : `UNKNOWN_ID_01`

### `B10-POSITIVE-XOF`

| Champ | IDs autorisés présents dans le contexte |
|---|---|
| `evidence_ids` | `OBS-0010` |
| `value_reference_ids` | `VAL-OBS-0010-AMOUNT` |
| `metric_reference_id` | ∅ |
| `uncertainties` | ∅ |
| `contradictions` | ∅ |
| `limitations` | ∅ |

Références générées reconnues :

- `evidence_ids` : `OBS-0010`
- `value_reference_ids` : `VAL-OBS-0010-AMOUNT`

Références inconnues anonymisées :

- `uncertainties` : `UNKNOWN_ID_01`

### `B11-NEGATIVE-KFCFA`

| Champ | IDs autorisés présents dans le contexte |
|---|---|
| `evidence_ids` | `OBS-0011` |
| `value_reference_ids` | `VAL-OBS-0011-AMOUNT` |
| `metric_reference_id` | ∅ |
| `uncertainties` | ∅ |
| `contradictions` | ∅ |
| `limitations` | ∅ |

Références générées reconnues :

- `evidence_ids` : `OBS-0011`
- `value_reference_ids` : `VAL-OBS-0011-AMOUNT`

Références inconnues anonymisées :

- `uncertainties` : `UNKNOWN_ID_01`

### `B12-EXPLICIT-ZERO`

| Champ | IDs autorisés présents dans le contexte |
|---|---|
| `evidence_ids` | `OBS-0012` |
| `value_reference_ids` | `VAL-OBS-0012-AMOUNT` |
| `metric_reference_id` | ∅ |
| `uncertainties` | ∅ |
| `contradictions` | ∅ |
| `limitations` | ∅ |

Références générées reconnues :

- `evidence_ids` : `OBS-0012`
- `value_reference_ids` : `VAL-OBS-0012-AMOUNT`

Références inconnues anonymisées :

- `uncertainties` : `UNKNOWN_ID_01`

### `B13-CONDITIONAL`

| Champ | IDs autorisés présents dans le contexte |
|---|---|
| `evidence_ids` | `OBS-0013` |
| `value_reference_ids` | `VAL-OBS-0013-AMOUNT` |
| `metric_reference_id` | ∅ |
| `uncertainties` | ∅ |
| `contradictions` | ∅ |
| `limitations` | `OBS-0013` |

Références générées reconnues :

- `evidence_ids` : `OBS-0013`
- `value_reference_ids` : `VAL-OBS-0013-AMOUNT`

Références inconnues anonymisées :

- `uncertainties` : `UNKNOWN_ID_01`

### `B14-UNIT-UNCERTAIN`

| Champ | IDs autorisés présents dans le contexte |
|---|---|
| `evidence_ids` | `OBS-0014` |
| `value_reference_ids` | ∅ |
| `metric_reference_id` | ∅ |
| `uncertainties` | ∅ |
| `contradictions` | ∅ |
| `limitations` | `OBS-0014` |

Références générées reconnues :

- Aucune.

Références inconnues anonymisées :

- `uncertainties` : `UNKNOWN_ID_01`

### `B18-LOW-OCR`

| Champ | IDs autorisés présents dans le contexte |
|---|---|
| `evidence_ids` | `OBS-0018` |
| `value_reference_ids` | `VAL-OBS-0018-AMOUNT` |
| `metric_reference_id` | ∅ |
| `uncertainties` | ∅ |
| `contradictions` | ∅ |
| `limitations` | `OBS-0018` |

Références générées reconnues :

- `evidence_ids` : `OBS-0018`
- `value_reference_ids` : `VAL-OBS-0018-AMOUNT`
- `limitations` : `OBS-0018`

Références synthétiques connues classées dans un autre espace :

- `uncertainties<-evidence_ids:OBS-0018`

### `B21-FOREIGN-CURRENCY`

| Champ | IDs autorisés présents dans le contexte |
|---|---|
| `evidence_ids` | `OBS-0021` |
| `value_reference_ids` | `VAL-OBS-0021-AMOUNT` |
| `metric_reference_id` | ∅ |
| `uncertainties` | ∅ |
| `contradictions` | ∅ |
| `limitations` | ∅ |

Références générées reconnues :

- `evidence_ids` : `OBS-0021`
- `value_reference_ids` : `VAL-OBS-0021-AMOUNT`

### `B23-PER-SHARE`

| Champ | IDs autorisés présents dans le contexte |
|---|---|
| `evidence_ids` | `OBS-0023` |
| `value_reference_ids` | `VAL-OBS-0023-PER_SHARE` |
| `metric_reference_id` | ∅ |
| `uncertainties` | ∅ |
| `contradictions` | ∅ |
| `limitations` | ∅ |

Références générées reconnues :

- `evidence_ids` : `OBS-0023`
- `value_reference_ids` : `VAL-OBS-0023-PER_SHARE`

Références inconnues anonymisées :

- `uncertainties` : `UNKNOWN_ID_01`

### `B24-UNREADABLE`

| Champ | IDs autorisés présents dans le contexte |
|---|---|
| `evidence_ids` | `OBS-0024` |
| `value_reference_ids` | ∅ |
| `metric_reference_id` | ∅ |
| `uncertainties` | ∅ |
| `contradictions` | ∅ |
| `limitations` | `OBS-0024` |

Références générées reconnues :

- Aucune.

Références inconnues anonymisées :

- `uncertainties` : `UNKNOWN_ID_01`

## Exemples anonymisés et causes probables

Les exemples inconnus sont affichés sous des alias (`UNKNOWN_ID_nn`); aucun texte ou identifiant brut non autorisé n'est exposé. Les IDs connus montrés ci-dessus proviennent des fixtures synthétiques.

- `id_malformed` indique un identifiant incompatible avec le regex commun; ne pas le corriger ni le remapper automatiquement.
- `id_not_in_allowlist` indique un ID bien formé absent de toutes les allow-lists de ce contexte.
- `id_valid_wrong_field` indique un ID connu dans une autre allow-list mais non autorisé pour le champ où il a été émis.
- `metric_reference_not_authorized` et `value_reference_missing` précisent les deux namespaces financiers, y compris lorsqu'un ID appartient à un autre champ.
- `draft_required_field_missing`, `draft_field_type_invalid`, `claim_evidence_missing`, `claim_type_invalid` et `claim_structurally_invalid` proviennent de la vérification structurale; les validateurs Python restent l'autorité.

Causes à examiner si des erreurs sont observées : confusion du modèle entre identifiants de preuve et valeurs, génération de nouveaux IDs au lieu de copier les IDs autorisés, difficulté à reproduire les listes longues ou ambiguïté de formulation dans un contexte multilingue. Ces causes sont des hypothèses diagnostiques, pas des conclusions établies par les seuls compteurs.

## Recommandations

1. Conserver les rejets stricts; ne pas élargir le regex ni les allow-lists et ne pas remplacer un ID inconnu par un ID existant.
2. Si le diagnostic confirme des erreurs, évaluer ensuite des changements isolés de sérialisation ou de présentation des IDs autorisés, sans élargir leurs droits, avec un benchmark distinct.
3. Comparer chaque draft au même contexte et conserver la revue humaine des affirmations sémantiques.
4. Répéter les essais avant de tirer des conclusions générales sur le modèle; le résultat dépend du petit corpus de scénarios et des paramètres matériels locaux.

Aucun document, prompt complet, texte brut de génération, montant ou texte source n'est inclus dans ce rapport. Ce diagnostic n'établit pas la fidélité sémantique des réponses.
