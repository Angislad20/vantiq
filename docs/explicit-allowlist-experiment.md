# VANTIQ Phase 5.4.4 — sérialisation explicite des allow-lists vides

Date UTC : `2026-12-10T13:46:55+00:00`
Modèle local : `qwen3:4b-instruct`
Paramètres partagés : `temperature=0`, `num_ctx=3072`, `num_predict=256`, `num_batch=128`, `timeout=180s`
Répétitions configurées : `1`
Scénarios synthétiques ciblés : `13` (B01-FACT, B07-FRENCH, B08-ENGLISH, B09-INTERLINGUAL, B10-POSITIVE-XOF, B11-NEGATIVE-KFCFA, B12-EXPLICIT-ZERO, B13-CONDITIONAL, B14-UNIT-UNCERTAIN, B18-LOW-OCR, B21-FOREIGN-CURRENCY, B23-PER-SHARE, B24-UNREADABLE)
Aucun prompt complet, texte de génération, extrait documentaire ni montant n'est conservé.

## Variantes

- **A — actuelle :** sérialisation `_context_payload()` existante et prompt versionné inchangé.
- **B — expérimentale :** même contexte, avec champs d'allow-list vides explicitement transmis (`authorized_evidence`, `authorized_values`, `metric_reference_ids`, `missing_information_ids`, `contradiction_ids`) et instruction bilingue additionnelle ciblant les IDs. Aucun composant de production n'est modifié.

Les deux requêtes sont appariées scénario par scénario, avec le même modèle, le même schéma JSON, `temperature=0`, `num_ctx`, `num_predict`, `num_batch` et timeout. L'ordre A/B alterne selon le scénario pour équilibrer lequel est appelé en premier. B change simultanément la sérialisation des allow-lists vides et l'instruction ciblée; l'effet de ces deux changements n'est donc pas isolé séparément.

Note de préparation : un premier passage à `num_ctx=2560` a bloqué 9 requêtes B sur l'estimation locale de taille avant envoi. Ces observations partielles ne sont pas incluses ci-dessous. Le run final a utilisé `num_ctx=3072` de manière identique pour A et B; les tests hors ligne ont confirmé que les 26 payloads tenaient dans ce garde-fou, et les 26 réponses ont été reçues.

## Comparaison agrégée réellement exécutée

| Mesure | A — actuelle | B — allow-lists explicites |
|---|---:|---:|
| Scénarios/appels tentés | 13 | 13 |
| Réponses reçues | 13 | 13 |
| Drafts structurellement valides | 13 | 13 |
| Drafts acceptés par les allow-lists | 1 | 9 |
| IDs inconnus | 10 | 2 |
| IDs connus dans le mauvais champ | 2 | 2 |
| IDs mal formés | 0 | 0 |
| Références de valeurs inexistantes | 1 | 0 |
| Références métriques non autorisées | 0 | 0 |
| Champs obligatoires manquants | 0 | 0 |
| Types de champs incorrects | 0 | 0 |
| Claims structurellement invalides | 0 | 0 |
| Taux d'acceptation allow-list | 7.7% | 69.2% |
| Durée HTTP murale moyenne (ms) | 36952.63 | 35811.04 |
| Durée de génération Ollama moyenne (`eval_duration`, ms) | 20712.84 | 18298.87 |
| Durée totale Ollama moyenne (`total_duration`, ms) | 36951.69 | 35809.14 |

### Erreurs de requête et de réponse

| Variante | Catégorie | Nombre |
|---|---|---:|
| A | aucune | 0 |
| B | aucune | 0 |

### Erreurs par champ

| Variante | Champ | IDs inconnus | Mauvais champ | Mal formés |
|---|---|---:|---:|---:|
| A | `contradictions` | 0 | 0 | 0 |
| A | `evidence_ids` | 0 | 0 | 0 |
| A | `limitations` | 0 | 0 | 0 |
| A | `metric_reference_id` | 0 | 0 | 0 |
| A | `uncertainties` | 9 | 2 | 0 |
| A | `value_reference_ids` | 1 | 0 | 0 |
| B | `contradictions` | 0 | 0 | 0 |
| B | `evidence_ids` | 0 | 0 | 0 |
| B | `limitations` | 0 | 0 | 0 |
| B | `metric_reference_id` | 0 | 0 | 0 |
| B | `uncertainties` | 2 | 2 | 0 |
| B | `value_reference_ids` | 0 | 0 | 0 |

## Résultat apparié par scénario

| Scénario | Rép. | A statut | A structure | A allow-list | A IDs inconnus | B statut | B structure | B allow-list | B IDs inconnus |
|---|---:|---|---|---|---:|---|---|---|---:|
| `B01-FACT` | 1 | ANALYZED | oui | non | 1 | ANALYZED | oui | oui | 0 |
| `B07-FRENCH` | 1 | ANALYZED | oui | non | 1 | ANALYZED | oui | oui | 0 |
| `B08-ENGLISH` | 1 | ANALYZED | oui | non | 1 | ANALYZED | oui | oui | 0 |
| `B09-INTERLINGUAL` | 1 | ANALYZED | oui | non | 1 | ANALYZED | oui | oui | 0 |
| `B10-POSITIVE-XOF` | 1 | ANALYZED | oui | non | 1 | ANALYZED | oui | non | 1 |
| `B11-NEGATIVE-KFCFA` | 1 | ANALYZED | oui | non | 1 | ANALYZED | oui | oui | 0 |
| `B12-EXPLICIT-ZERO` | 1 | ANALYZED | oui | non | 1 | ANALYZED | oui | oui | 0 |
| `B13-CONDITIONAL` | 1 | ANALYZED | oui | non | 0 | ANALYZED | oui | non | 0 |
| `B14-UNIT-UNCERTAIN` | 1 | ANALYZED | oui | non | 1 | ANALYZED | oui | non | 1 |
| `B18-LOW-OCR` | 1 | ANALYZED | oui | non | 0 | ANALYZED | oui | non | 0 |
| `B21-FOREIGN-CURRENCY` | 1 | ANALYZED | oui | oui | 0 | ANALYZED | oui | oui | 0 |
| `B23-PER-SHARE` | 1 | ANALYZED | oui | non | 1 | ANALYZED | oui | oui | 0 |
| `B24-UNREADABLE` | 1 | ANALYZED | oui | non | 1 | ANALYZED | oui | oui | 0 |

## Interprétation

Dans cet essai apparié, B a été acceptée par les allow-lists dans 9 scénarios contre 1 pour A, tandis que les IDs inconnus sont passés de 10 à 2 et que les références de valeur manquantes de 1 à 0. C'est une amélioration observée sur cet échantillon de 13 scénarios. Les références connues utilisées dans le mauvais champ restent à 2 dans les deux variantes; B échoue encore sur 4 scénarios côté allow-list.

Cette observation ne suffit pas à conclure à une amélioration générale : une seule répétition a été exécutée, et B combine l'ajout des listes vides à la consigne explicite. La mesure ne permet pas de séparer leurs effets ni d'établir une qualité sémantique. Elle justifie une expérience plus large, pas une intégration automatique en production.

Les taux affichés décrivent uniquement ces scénarios synthétiques, ces répétitions et cette exécution locale. Ils ne constituent pas une estimation statistiquement représentative de la fiabilité générale de Qwen.

Une différence A/B peut être rapportée comme observation de cet essai apparié. Elle ne permet pas d'attribuer séparément l'effet à la sérialisation vide ou à l'instruction additionnelle, car B combine les deux. Une amélioration générale ne doit pas être conclue si les erreurs ne baissent pas de façon cohérente à travers les scénarios et répétitions.

Les durées murales comprennent l'appel HTTP local et l'inférence. `eval_duration` mesure le temps de génération renvoyé par Ollama; `total_duration` couvre la durée Ollama totale. Les valeurs absentes, nulles ou négatives sont exclues des moyennes, de même que les réponses HTTP en erreur.

Aucun ID n'a été normalisé, remplacé ou autorisé automatiquement. Le script n'utilise pas les validateurs pour assouplir les décisions : il mesure leur résultat avec les règles existantes.

## Limites et conclusion

Le test ne valide pas la justesse sémantique des claims, la qualité financière, ni la fidélité à des documents réels. Les fixtures sont synthétiques uniquement. Aucun résultat simulé n'est mélangé aux résultats réels; les tests simulés sont vérifiés séparément dans la suite hors ligne.

La variante B reste expérimentale. Ce rapport ne modifie et ne recommande pas l'activation automatique de B dans le comportement de production.
