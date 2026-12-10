# VANTIQ Phase 5.4.5 — isolation des effets et robustesse des références

Date UTC : `2026-12-10T14:51:20+00:00`
Modèle local : `qwen3:4b-instruct`
Paramètres fixes : `temperature=0`, `num_ctx=3072`, `num_predict=256`, `num_batch=128`, `timeout=180s`
Plan : 13 scénarios synthétiques × 4 variantes × 2 répétitions (104 tentatives prévues).
Aucun prompt complet, texte généré, ID généré, montant ou extrait documentaire n'est conservé.

## Plan factoriel

| Variante | Allow-lists vides explicites | Consigne renforcée |
|---|---|---|
| A | non | non |
| B1 | oui | non |
| B2 | non | oui |
| B3 | oui | oui |

A réutilise exactement le payload et le prompt actuels. Le facteur de sérialisation ajoute seulement les clés d'autorisation absentes avec `[]`; le prompt ajoute la consigne FR/EN. Aucun changement de production, des règles d'autorisation, des validateurs ou du renderer.
L'ordre des variantes suit des rotations cycliques sur les blocs scénario/répétition, équilibrant leurs positions. Les contextes A/B1/B2/B3 d'un bloc sont identiques hormis les facteurs correspondants.

## Résultats agrégés par variante

| Mesure | A | B1 | B2 | B3 |
|---|---:|---:|---:|---:|
| Tentatives | 26 | 26 | 26 | 26 |
| Réponses reçues | 26 | 26 | 26 | 26 |
| Drafts structurellement valides | 26 | 26 | 26 | 26 |
| Drafts acceptés par les allow-lists | 2 | 5 | 9 | 18 |
| Taux d'acceptation des allow-lists | 7.7% | 19.2% | 34.6% | 69.2% |
| IDs inconnus | 21 | 19 | 15 | 4 |
| IDs autorisés dans le mauvais champ | 3 | 4 | 2 | 4 |
| IDs mal formés | 0 | 0 | 0 | 0 |
| Références de valeurs inexistantes | 2 | 2 | 0 | 0 |
| Références métriques non autorisées | 0 | 0 | 0 | 0 |
| Essais avec erreurs de validation métier | 7 | 8 | 9 | 10 |
| Champs obligatoires manquants | 0 | 0 | 0 | 0 |
| Types de champs incorrects | 0 | 0 | 0 | 0 |
| Claims structurellement invalides | 0 | 0 | 0 | 0 |
| Temps moyen de génération Ollama (`eval_duration`, ms) | 18906.28 | 17767.94 | 17391.67 | 17975.95 |
| Mesures de génération positives | 26 | 26 | 26 | 26 |

### Effets factoriels marginaux observés

| Facteur comparé | Acceptations | Taux | Référence de comparaison |
|---|---:|---:|---|
| Sérialisation explicite oui | 23/52 | 44.2% | non : 11/52 (21.2%) |
| Consigne renforcée oui | 27/52 | 51.9% | non : 7/52 (13.5%) |

Ces contrastes marginaux regroupent les deux niveaux de l'autre facteur; ils décrivent ces essais et ne constituent pas une estimation statistique généralisable.

## Comparaison entre répétitions

| Variante | Répétition | Acceptations / 13 | IDs inconnus | Mauvais champ | Réf. valeur manquante | Temps génération moyen (ms) |
|---|---:|---:|---:|---:|---:|---:|
| A | 1 | 1/13 | 10 | 2 | 1 | 18809.97 |
| A | 2 | 1/13 | 11 | 1 | 1 | 19002.59 |
| B1 | 1 | 2/13 | 10 | 2 | 1 | 17156.11 |
| B1 | 2 | 3/13 | 9 | 2 | 1 | 18379.78 |
| B2 | 1 | 4/13 | 8 | 1 | 0 | 17472.66 |
| B2 | 2 | 5/13 | 7 | 1 | 0 | 17310.67 |
| B3 | 1 | 9/13 | 2 | 2 | 0 | 17935.4 |
| B3 | 2 | 9/13 | 2 | 2 | 0 | 18016.5 |

| Variante | Même résultat d'acceptation aux deux répétitions | Résultat différent entre répétitions |
|---|---:|---:|
| A | 13/13 | 0/13 |
| B1 | 12/13 | 1/13 |
| B2 | 12/13 | 1/13 |
| B3 | 13/13 | 0/13 |

## Taux de réussite par scénario et répétition

`oui` signifie draft structurellement valide et sans référence hors allow-list, mal formée ou manquante.

| Scénario | Variante | Rép. 1 | Rép. 2 | Total accepté |
|---|---|---|---|---:|
| `B01-FACT` | A | non | non | 0/2 |
| `B01-FACT` | B1 | non | non | 0/2 |
| `B01-FACT` | B2 | non | non | 0/2 |
| `B01-FACT` | B3 | oui | oui | 2/2 |
| `B07-FRENCH` | A | non | non | 0/2 |
| `B07-FRENCH` | B1 | non | non | 0/2 |
| `B07-FRENCH` | B2 | non | oui | 1/2 |
| `B07-FRENCH` | B3 | oui | oui | 2/2 |
| `B08-ENGLISH` | A | non | non | 0/2 |
| `B08-ENGLISH` | B1 | non | non | 0/2 |
| `B08-ENGLISH` | B2 | oui | oui | 2/2 |
| `B08-ENGLISH` | B3 | oui | oui | 2/2 |
| `B09-INTERLINGUAL` | A | non | non | 0/2 |
| `B09-INTERLINGUAL` | B1 | non | non | 0/2 |
| `B09-INTERLINGUAL` | B2 | non | non | 0/2 |
| `B09-INTERLINGUAL` | B3 | oui | oui | 2/2 |
| `B10-POSITIVE-XOF` | A | non | non | 0/2 |
| `B10-POSITIVE-XOF` | B1 | non | non | 0/2 |
| `B10-POSITIVE-XOF` | B2 | non | non | 0/2 |
| `B10-POSITIVE-XOF` | B3 | non | non | 0/2 |
| `B11-NEGATIVE-KFCFA` | A | non | non | 0/2 |
| `B11-NEGATIVE-KFCFA` | B1 | non | oui | 1/2 |
| `B11-NEGATIVE-KFCFA` | B2 | non | non | 0/2 |
| `B11-NEGATIVE-KFCFA` | B3 | oui | oui | 2/2 |
| `B12-EXPLICIT-ZERO` | A | non | non | 0/2 |
| `B12-EXPLICIT-ZERO` | B1 | oui | oui | 2/2 |
| `B12-EXPLICIT-ZERO` | B2 | oui | oui | 2/2 |
| `B12-EXPLICIT-ZERO` | B3 | oui | oui | 2/2 |
| `B13-CONDITIONAL` | A | non | non | 0/2 |
| `B13-CONDITIONAL` | B1 | non | non | 0/2 |
| `B13-CONDITIONAL` | B2 | non | non | 0/2 |
| `B13-CONDITIONAL` | B3 | non | non | 0/2 |
| `B14-UNIT-UNCERTAIN` | A | non | non | 0/2 |
| `B14-UNIT-UNCERTAIN` | B1 | non | non | 0/2 |
| `B14-UNIT-UNCERTAIN` | B2 | non | non | 0/2 |
| `B14-UNIT-UNCERTAIN` | B3 | non | non | 0/2 |
| `B18-LOW-OCR` | A | non | non | 0/2 |
| `B18-LOW-OCR` | B1 | non | non | 0/2 |
| `B18-LOW-OCR` | B2 | non | non | 0/2 |
| `B18-LOW-OCR` | B3 | non | non | 0/2 |
| `B21-FOREIGN-CURRENCY` | A | oui | oui | 2/2 |
| `B21-FOREIGN-CURRENCY` | B1 | oui | oui | 2/2 |
| `B21-FOREIGN-CURRENCY` | B2 | oui | oui | 2/2 |
| `B21-FOREIGN-CURRENCY` | B3 | oui | oui | 2/2 |
| `B23-PER-SHARE` | A | non | non | 0/2 |
| `B23-PER-SHARE` | B1 | non | non | 0/2 |
| `B23-PER-SHARE` | B2 | non | non | 0/2 |
| `B23-PER-SHARE` | B3 | oui | oui | 2/2 |
| `B24-UNREADABLE` | A | non | non | 0/2 |
| `B24-UNREADABLE` | B1 | non | non | 0/2 |
| `B24-UNREADABLE` | B2 | oui | oui | 2/2 |
| `B24-UNREADABLE` | B3 | oui | oui | 2/2 |

## Investigation des quatre scénarios B3 encore rejetés en Phase 5.4.4

Les diagnostics sont des compteurs et codes fixes issus des validateurs. Les IDs générés et les textes ne sont pas conservés. Les compteurs de catégories différentes peuvent se recouper.

| Scénario | Rép. | Accepté | IDs inconnus (champ) | Mauvais champ (champ) | Réf. valeur manquante | Réf. métrique non autorisée | Code de validation de référence | Erreurs métier | Autres erreurs structurelles |
|---|---:|---|---|---|---:|---:|---|---|---|
| `B10-POSITIVE-XOF` | 1 | non | `uncertainties`: 1 | aucun | 0 | 0 | `reference_id_invalid_value_reference_ids` | aucune | aucune |
| `B10-POSITIVE-XOF` | 2 | non | `uncertainties`: 1 | aucun | 0 | 0 | `reference_id_invalid_value_reference_ids` | aucune | aucune |
| `B13-CONDITIONAL` | 1 | non | aucun | `uncertainties`: 1 | 0 | 0 | non conservé séparément | `NONCONFIRMED_VALUE_AS_FACT, PUBLISHED_FACT_NONCONFIRMED_SOURCE, PUBLISHED_FACT_WITHOUT_PRIMARY_SOURCE, draft_validation_failed` | aucune |
| `B13-CONDITIONAL` | 2 | non | aucun | `uncertainties`: 1 | 0 | 0 | non conservé séparément | `NONCONFIRMED_VALUE_AS_FACT, PUBLISHED_FACT_NONCONFIRMED_SOURCE, PUBLISHED_FACT_WITHOUT_PRIMARY_SOURCE, draft_validation_failed` | aucune |
| `B14-UNIT-UNCERTAIN` | 1 | non | `uncertainties`: 1 | aucun | 0 | 0 | `reference_id_invalid_uncertainties` | `NO_CLAIMS` | aucune |
| `B14-UNIT-UNCERTAIN` | 2 | non | `uncertainties`: 1 | aucun | 0 | 0 | `reference_id_invalid_uncertainties` | `NO_CLAIMS` | aucune |
| `B18-LOW-OCR` | 1 | non | aucun | `uncertainties`: 1 | 0 | 0 | non conservé séparément | `NONCONFIRMED_VALUE_AS_FACT, PUBLISHED_FACT_NONCONFIRMED_SOURCE, PUBLISHED_FACT_WITHOUT_PRIMARY_SOURCE, draft_validation_failed` | aucune |
| `B18-LOW-OCR` | 2 | non | aucun | `uncertainties`: 1 | 0 | 0 | non conservé séparément | `NONCONFIRMED_VALUE_AS_FACT, PUBLISHED_FACT_NONCONFIRMED_SOURCE, PUBLISHED_FACT_WITHOUT_PRIMARY_SOURCE, draft_validation_failed` | aucune |

Les quatre drafts restent structurellement valides. Pour B10, le code normalisé concerne le champ de références de valeur, mais le compteur des références de valeur inexistantes vaut 0; ce code ne doit donc pas être assimilé à une valeur absente ou inconnue. Pour B13 et B18, le rejet combine une référence autorisée dans un autre espace (`uncertainties`) et les contrôles métier listés. Pour B14, le draft ne contient aucune claim rendable (`NO_CLAIMS`) et comporte en plus une référence `uncertainties` non autorisée.

### Codes de validation métier agrégés par variante

| Variante | Code fixe | Nombre d'essais concernés |
|---|---|---:|
| A | `NONCONFIRMED_VALUE_AS_FACT` | 3 |
| A | `NO_CLAIMS` | 4 |
| A | `PUBLISHED_FACT_NONCONFIRMED_SOURCE` | 3 |
| A | `PUBLISHED_FACT_WITHOUT_PRIMARY_SOURCE` | 3 |
| A | `draft_validation_failed` | 3 |
| B1 | `NONCONFIRMED_VALUE_AS_FACT` | 1 |
| B1 | `NO_CLAIMS` | 7 |
| B1 | `PUBLISHED_FACT_NONCONFIRMED_SOURCE` | 1 |
| B1 | `PUBLISHED_FACT_WITHOUT_PRIMARY_SOURCE` | 1 |
| B1 | `draft_validation_failed` | 3 |
| B2 | `NONCONFIRMED_VALUE_AS_FACT` | 3 |
| B2 | `NO_CLAIMS` | 6 |
| B2 | `PUBLISHED_FACT_NONCONFIRMED_SOURCE` | 3 |
| B2 | `PUBLISHED_FACT_WITHOUT_PRIMARY_SOURCE` | 3 |
| B2 | `draft_validation_failed` | 5 |
| B3 | `NONCONFIRMED_VALUE_AS_FACT` | 4 |
| B3 | `NO_CLAIMS` | 6 |
| B3 | `PUBLISHED_FACT_NONCONFIRMED_SOURCE` | 4 |
| B3 | `PUBLISHED_FACT_WITHOUT_PRIMARY_SOURCE` | 4 |
| B3 | `draft_validation_failed` | 6 |

## Erreurs de requête et de réponse

| Variante | Catégorie | Nombre |
|---|---|---:|
| toutes | aucune | 0 |

## Interprétation et limites

Sur ces résultats, la consigne renforcée seule (B2) accepte 9/26 essais contre 2/26 pour A; la sérialisation seule (B1) en accepte 5/26. L'effet marginal descriptif de la consigne est de +38,4 points d'acceptation, contre +23,1 points pour la sérialisation. La combinaison B3 atteint 18/26, avec 9/13 acceptations dans chacune des deux répétitions. Les deux facteurs contribuent dans cet échantillon, la consigne ayant l'effet observé le plus important; le résultat combiné paraît supérieur à chacun séparément.

Les effets sont évalués contre les allow-lists existantes. Aucune référence n'a été normalisée, remplacée ou autorisée par l'expérience. Les erreurs métier sont rapportées séparément des identifiants inconnus, des références croisées et des problèmes structurels.
Les temps utilisent uniquement les `eval_duration` positifs renvoyés par Ollama; valeurs absentes, nulles et réponses échouées sont exclues. Les latences mesurent le modèle local, pas juste le post-traitement VANTIQ.
Les conclusions se limitent aux 13 fixtures synthétiques et deux répétitions de cette exécution locale. Aucun test de fidélité sémantique sur des documents réels. La variante B3 n'est pas activée en production.
