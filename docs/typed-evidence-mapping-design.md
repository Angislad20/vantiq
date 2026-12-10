# VANTIQ Phase 5.4.12 — conception du Typed Evidence Mapping

Date : 2026-12-10  
Statut : conception proposée, non implémentée  
Périmètre : relations déterministes entre les exigences, les concepts et les preuves Financial QA.

## 1. Décision de conception

Les métadonnées existantes suffisent déjà à établir une grande partie des correspondances entre une demande et les preuves structurées : `ClassifiedIntent` contient des concepts et des codes demandés ; `ObservationEvidence` et `MetricEvidence` portent des `metric_code`, entités et périodes ; les métriques calculées conservent les IDs de leurs observations d’entrée.

La lacune principale est la projection de ces relations dans QuestionCoverage. Le catalogue `MetricConceptRef` est exploitable, mais le moteur 5.4.11 le duplique en partie dans `_REFERENCE_CLASSIFIER`. L’adaptateur actuel perd aussi des relations déjà présentes dans `EvidencePackage` : période primaire/comparative des observations, IDs d’entrée des métriques calculées et liens source des contradictions. Les gaps, quant à eux, n’ont actuellement pas de cible typée.

La recommandation est de ne pas ajouter un `concept_key` redondant à toutes les preuves. Construire plutôt un **sidecar versionné de relations typées**, à partir des codes et liens qui existent déjà, puis un lien distinct entre ce concept et chaque exigence. Un lien inconnu reste inconnu ; les IDs, libellés et scores de retrieval ne peuvent pas le créer.

## 2. Modèle proposé

### 2.1 `EvidenceConceptLink` — relation stable entre preuve et concept

Objet immuable recommandé :

| Champ | Rôle |
|---|---|
| `link_id` | Identifiant stable de la relation |
| `evidence_id` | ID d’une preuve existant dans l’`EvidencePackage` |
| `concept_key` | Concept canonique issu du catalogue contrôlé |
| `relationship_role` | `direct_observation`, `calculated_result`, `component_input`, `proxy`, `context_only` ou `unknown` |
| `link_status` | `confirmed`, `candidate`, `withheld` ou `unknown` |
| `relationship_origin` | Source du lien : code structuré, catalogue, moteur financier, règle QA ou revue humaine |
| `relationship_rule_id` | Règle exacte ayant établi le lien |
| `concept_catalogue_version` | Version de la correspondance concept/code |
| `relationship_version` | Version du générateur de relations |

L’entité, la période, la famille, le type de source et les statuts épistémiques doivent être lus depuis la preuve source et contrôlés au moment de l’usage. Si une capture de portée est nécessaire pour l’audit, elle doit être comparée à la preuve d’origine ; elle ne doit pas devenir une seconde vérité modifiable.

Les rôles empêchent de traiter comme équivalents :

- une observation publiée et un résultat calculé ;
- une composante utilisée dans une formule et le résultat de cette formule ;
- un proxy comptable et le concept qu’il approche ;
- une mesure annuelle et un taux de variation ;
- un contexte utile et une preuve qui répond directement.

Les tableaux `observation_codes` et `calculated_codes` de `MetricConceptRef` ne décrivent pas toujours ces rôles par code. Pour les relations nécessitant cette distinction, une table de bindings typés, contrôlée et versionnée, est préférable à une interprétation implicite des listes actuelles.

### 2.2 `RequirementEvidenceRelation` — lien propre à une question

`EvidenceConceptLink` n’établit pas à lui seul qu’une preuve répond à une question particulière. Une seconde structure est donc recommandée :

| Champ | Rôle |
|---|---|
| `request_id`, `requirement_key` | Exigence précise à évaluer |
| `evidence_id` | Preuve déjà présente dans le paquet autorisé |
| `relation_kind` | `supports`, `blocks`, `contradicts` ou `candidate_only` |
| `scope_match` | Résultat déterministe des contrôles d’entité, période et type de preuve |
| `relationship_rule_id` | Règle exacte ayant établi le lien |
| `link_status` | `confirmed`, `candidate`, `rejected` ou `unknown` |

Une référence présente dans le paquet ne devient pas automatiquement un lien. La relation doit respecter le concept, le rôle, l’entité, l’exercice, la famille de preuve et les statuts de qualité de l’exigence.

### 2.3 Portée et valeurs inconnues

La portée doit distinguer `exact`, `inherited_from_request`, `comparative`, `global` explicitement déclaré et `unknown`. Une valeur absente n’est jamais un joker : une entité inconnue ne satisfait pas une exigence d’entité résolue ; une période inconnue ne satisfait pas une période demandée. Une portée héritée du paquet doit garder son origine, notamment lorsque l’entité n’est qu’une hypothèse de corpus.

Les IDs d’observation ou de métrique ne sont jamais interprétés pour en extraire un code, un concept ou une période.

## 3. Origines de relations acceptables

| Origine | Exemple | Usage proposé |
|---|---|---|
| Code structuré de l’observation | `ObservationEvidence.metric_code`, `entity_id`, `fiscal_year`, `is_primary_source` | Relation à un poste publié après correspondance exacte au catalogue et vérification de portée |
| Catalogue financier | `MetricConceptRef.concept_key` vers ses codes d’observation/calcul | Relation déterministe versionnée ; ne pas assimiler automatiquement tous les codes d’un concept |
| Sortie du Financial Engine | `MetricEvidence.metric_code`, `entity_id`, exercice, formule et IDs d’entrées | Résultat calculé ; ne pas recalculer ni confondre avec ses composantes |
| Lien documentaire structuré | `PassageEvidence.linked_observation_ids` | Relation passage → observation par ID explicite ; le passage ne reçoit pas automatiquement le concept de la question |
| Constat analytique structuré | `AnalyticalEvidence.related_observation_ids` et `related_anomaly_ids` | Traçabilité vers les éléments reliés ; le constat reste de type analytique |
| Règle QA versionnée | Règle nommée et testée de création d’un gap ou d’une contradiction | Peut établir une portée si cette portée est enregistrée explicitement par la règle |
| Revue humaine | Décision documentée, auteur/date/version | Usage conditionné à une preuve et à une procédure de revue auditables |
| Texte libre, ID ou score BM25 seul | Libellé, résumé, nom d’ID, pertinence retrieval | Ne crée jamais un lien confirmé ni une autorisation d’abstention |

Le `metric_code` de l’observation est un code canonique préparé lors de la normalisation des états financiers ; ce n’est pas nécessairement un identifiant imprimé dans le document. Son lien à la source doit rester traçable via l’observation, son libellé publié, le document, la page et la règle de normalisation.

## 4. Concepts financiers et bilinguisme

Le catalogue `MetricConceptRef` de `financial_qa/question_classifier.py` relie déjà un `concept_key` à des codes d’observation, des codes calculés et des états financiers. `ClassifiedIntent` expose les `requested_metrics`, `requested_observation_codes` et `requested_calculated_codes`. Les codes sont toutefois aplatis en unions : ils ne conservent pas le binding code → concept → rôle lorsque plusieurs concepts sont demandés.

Le futur résolveur devrait récupérer chaque concept par `concept_key` dans un catalogue versionné, puis appliquer ses bindings typés. Une API publique de consultation du catalogue est préférable à une seconde table partielle comme le `_REFERENCE_CLASSIFIER` du moteur QuestionCoverage.

Pour le bilinguisme, `FinancialTerm` porte déjà `concept_key`, labels FR/EN, `mapping_status`, référentiels et note. Le glossaire est versionné, mais la `QueryExpansion` transmise à Financial QA ne conserve que les clés, alias ajoutés, clés ambiguës retenues et avertissements ; `ClassifiedIntent` ne mémorise pas explicitement l’origine linguistique de chaque concept. Le glossaire sert d’abord au retrieval : une expansion `contextual` est un candidat de concept, pas une preuve d’équivalence comptable universelle. Le moteur doit conserver la version, le statut et l’avertissement, puis exiger un code d’observation ou de métrique exact.

## 5. Lacunes et contradictions typées

### Lacunes

`MissingInformationRecord` contient un `gap_category`, une année optionnelle, un statut épistémique et des champs descriptifs. Il ne contient ni entité, ni concept visé, ni type d’exigence, ni référence exacte à une exigence, ni règle de création. Certaines catégories sont typées, mais elles peuvent couvrir plusieurs concepts ou demandes.

Pour une cible fiable, ajouter dans une enveloppe latérale future un `GapScope` explicite : entité et statut de résolution, périodes, `target_concept_key` éventuel, `target_requirement_kind`, `scope_status`, `origin_rule_id` et version. La relation à une exigence ne sera créée que si tous les champs requis concordent. Une catégorie générale comme `missing_notes_to_financial_statements` ne suffit pas, à elle seule, à bloquer n’importe quelle exigence causale.

### Contradictions

`ContradictionRecord` distingue le type, l’exercice, l’état épistémique et la résolution, mais les deux sources sont des chaînes `source_a` / `source_b`. `ContextBuilder` récupère actuellement des IDs `OBS-*` par expression régulière dans ces chaînes. C’est un parsing déterministe, mais le contrat ne garantit pas que ces fragments soient des références structurées.

La conception cible ajoute une liste validée `source_evidence_ids` au sidecar de contradiction, créée à l’endroit où les observations sources sont connues. Elle permet d’établir une divergence entre preuves précises. Une contradiction peut soutenir une exigence `discrepancy` selon une règle donnée ; elle ne prouve pas une cause économique ni une information manquante.

## 6. Chemin de données cible

```text
Question originale
  → ClassifiedIntent + résolution terminologique versionnée
  → exigences structurées et portée temporelle explicite
  → EvidencePackage existant
  → EvidenceConceptLink (codes exacts, catalogue, rôles)
  → RequirementEvidenceRelation (supports / blocks / contradicts)
  → CoverageEvidencePackage avec portée conservée
  → QuestionCoverageEngine en mode shadow
  → résultat auditable, sans autorisation de production
```

`FinancialContext` est une projection ultérieure, non la source du mapping : il conserve déjà dans `EvidenceReference` des `metric_code`, `entity_id`, exercice, `period_role` et IDs d’observations sources ; `FinancialValueReference` conserve aussi `metric_code` et provenance. Il n’expose toutefois pas de `concept_key` ou de relations gap → exigence. Il ne faut donc pas construire une correspondance à partir du texte rendu dans le contexte.

## 7. Migration progressive

1. **Catalogue consultable sans duplication.** Versionner le catalogue existant et exposer une recherche par clé conceptuelle ; ne pas changer le comportement du classifier.
2. **Projection latérale.** Construire les `EvidenceConceptLink` depuis les `metric_code` et objets QA existants. Garder `EvidencePackage`, Financial QA V1/V2 et les fichiers de données inchangés.
3. **Préserver les relations qui existent.** Projeter `is_primary_source` / rôle de période, codes métriques, numérateurs/dénominateurs, IDs reliés, extraction et statut de revue. Rejeter les portées inconnues pour toute correspondance qui demande une portée exacte.
4. **Gaps et contradictions.** Ajouter leurs cibles et sources structurées dans un sidecar issu des règles QA ; ne pas parser descriptions, noms d’ID ou chaînes `source_a`/`source_b` pour produire des liens confirmés.
5. **Bilingue explicite.** Passer au mapping la `MultilingualQAResult` ou une projection typée qui conserve la version terminologique, la langue, les concepts candidats, les mappings retenus et les mappings suspendus.
6. **Évaluation shadow.** Comparer à l’oracle 5.4.10 inchangé et à des fixtures `EvidencePackage` synthétiques indépendantes ; aucun résultat du moteur ne déclenche de changement Financial QA ni d’autorisation V2.

Tout ajout de champs aux contrats historiques devra être évalué séparément pour compatibilité de sérialisation. La première implémentation devrait éviter ces migrations en produisant un paquet latéral versionné.

## 8. Critères d’acceptation de la phase d’implémentation

- Exactitude de la décomposition évaluée séparément de la qualité des liens.
- Chaque lien accepté possède une preuve source, un concept, un rôle, une portée, une origine, une règle et une version vérifiables.
- Liens de faits fondés sur des codes d’observation exacts ; liens de métriques calculées fondés sur des codes calculés exacts.
- Les entrées de formule restent des composantes et ne sont pas promues en résultat calculé.
- Les preuves comparatives, années N-1 et exercices courants sont distingués explicitement.
- Une entité ou une période inconnue ne devient pas une correspondance universelle.
- Les gaps ciblent une notion et une portée typées ; les contradictions ciblent leurs preuves sources structurées.
- Les requêtes multi-concepts ne croisent pas les codes aplatis entre exigences.
- `contextual` et `ambiguous` du glossaire restent visibles ; aucune équivalence de référentiel n’est ajoutée par défaut.
- Tests négatifs sur mauvais concept, rôle, entité, exercice, unité, statut, source et relation de gap/contradiction.
- **Zéro faux positif d’autorisation d’abstention** sur l’oracle et les tests adversariaux ; précision des supports et bloqueurs rapportée avant le rappel.
- Le rappel peut rester inférieur à 100 % si une relation n’est pas démontrée. Aucune annotation de 5.4.10 n’est changée pour améliorer les scores.

## 9. Décision

Un nouveau modèle `EvidenceConceptLink` est utile comme relation auditée, mais ne doit pas recopier les métadonnées déjà présentes dans les objets source ni confondre concept et exigence. La proposition retenue est donc une couche latérale en deux liens : `EvidenceConceptLink` versionné, puis `RequirementEvidenceRelation` scope-aware. Cette approche réutilise les codes du Financial Engine et du catalogue Financial QA, améliore la couverture testable sans correspondance permissive et conserve les contrats historiques.
