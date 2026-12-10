# VANTIQ Phase 5.4.12 — rapport d’audit Typed Evidence Mapping

Date : 2026-12-10  
Statut : `AUDIT_COMPLETE` — conception uniquement  
Sources examinées : Financial QA, Financial Engine, `document_intelligence`, Multilingual QA, génération Phase 5 et oracle 5.4.10.

## 1. Conclusion exécutive

Les cinq faux négatifs de 5.4.11 n’ont pas une cause unique et ne démontrent pas tous un manque de métadonnées dans Financial QA.

- Les observations et métriques réelles possèdent déjà des codes canoniques, une entité, une période et une provenance ; l’adaptateur 5.4.11 transporte leur `metric_code`. Ces champs suffiraient pour plusieurs relations si les EvidencePackage de test contenaient réellement ces codes.
- Les inventaires synthétiques de l’oracle 5.4.10 n’incluent ni `metric_code` ni `concept_key` pour ces observations. Les liaisons de référence ne sont donc pas reconstructibles depuis ces seuls inventaires sans consulter une annotation attendue ou deviner à partir d’un ID.
- Le cas de marge est un véritable problème de résolution de concept : le classificateur considère « marge » ambiguë et le concept oracle `synthetic_margin` n’existe pas dans le catalogue de production.
- Le cas causal a aussi un périmètre temporel implicite dans l’oracle et une relation gap → exigence absente des contrats QA réels.
- Pour l’anglais, le glossaire bilingue apporte une expansion de recherche `revenue` → « chiffre d’affaires », mais QuestionCoverage ne reçoit pas directement la provenance de cette expansion.

Le meilleur chemin est de réutiliser `metric_code`, `MetricConceptRef`, les IDs de provenance et les portées existantes, puis de produire des relations latérales versionnées. Il ne faut ni élargir les correspondances sur période seule ni intégrer les autorisations d’abstention.

## 2. Inventaire des métadonnées existantes

| Structure | Champs pertinents et origine | Portée et fiabilité | Relation qu’elle peut démontrer | Limites actuelles |
|---|---|---|---|---|
| `MetricConceptRef` — `financial_qa/evidence_models.py`, catalogue dans `question_classifier.py` | `concept_key`, `kind`, `observation_codes`, `calculated_codes`, `statements`, libellé FR | Catalogue déterministe en code ; pas de version propre au catalogue ni de confiance par binding | Concept demandé → ensemble contrôlé de codes candidats | Les codes sont des listes non qualifiées par rôle. `component`, `proxy`, `calculated_result` ou `growth` ne sont pas distingués pour chaque code. |
| `ClassifiedIntent` | `requested_metrics`, codes observation/calcul, années, entité et statut d’entité, ambiguïtés, causalité, confiance générale | Produit par classification déterministe de la question (parfois enrichie par alias multilingues) | Concepts et codes demandés ; années explicites ; entité supposée/résolue/hors corpus | Les codes observation/calcul sont aplatis en unions, sans binding par concept. La confiance est globale, pas attachée à chaque concept. |
| `ObservationEvidence` | ID, `metric_code`, entité, FY, état, label, unité, source, page, source primaire ou comparative, vérification et statut épistémique | Issu de `Observation` et de la couche normalisée Phase 2 ; `metric_code` est une classification interne traçable à la ligne publiée | Code d’observation ↔ entité/FY/poste ; provenance vers document/page ; distinction primaire/comparatif | Le code est interne, pas nécessairement imprimé dans l’état. L’adaptateur QuestionCoverage ne conserve pas `is_primary_source`, `statement`, label, unité, document/page ni rôle primaire/comparatif. |
| `MetricEvidence` / `MetricRecord` | `metric_code`, entité, FY, formule, unité, statuts qualité, IDs numérateur/dénominateur et sources | Sortie pré-calculée de Financial Engine ; QA ne recalcule pas la métrique | Code de métrique calculée ↔ entité/période ; formule et observations utilisées | `coverage_package_from_evidence_package` conserve le code mais pas les IDs des observations d’entrée ; il réduit la portée à `metric.fiscal_year`. |
| `PassageEvidence` / `RetrievedPassage` | Entité, FY et FY couverts, document/page/section, type, méthode d’extraction, qualité, revue humaine, IDs d’observations liées | Provenance documentaire/retrieval ; les IDs liés sont des références explicites | Passage → observation par `linked_observation_ids` ; portée par document/période | Pas de code conceptuel direct. `PassageEvidence` n’expose pas le score OCR numérique ni le champ `extraction_quality` de `RetrievedPassage`. Le score BM25 ne prouve pas un lien de concept. |
| `AnalyticalEvidence` | Entité, périodes, origine du constat, IDs d’observations/anomalies reliées | Couche analytique distincte des documents primaires | Constat → observations/anomalies exactes, par IDs structurés | Pas de relation directe entre le constat et un concept de question ; doit rester `analytical_finding`. |
| `MissingInformationRecord` | `gap_category`, FY optionnelle, état épistémique, description, impact, source supplémentaire requise | Créé par règles de `evidence_builder.py` | Catégorie et portée temporelle quand renseignée | Pas d’entité, concept cible, famille d’exigence, ID d’exigence, origine/version de la règle ni relation aux preuves qui ont déclenché le gap. Description et identifiant ne sont pas des liens typés. |
| `ContradictionRecord` | Type de contradiction, FY, état épistémique/résolution, chaînes `source_a`/`source_b`, valeurs et écart | Créé par règles déterministes QA | Le type peut qualifier une divergence ; l’année et la résolution sont disponibles | Pas d’IDs sources structurés ni d’entité propre. `ContextBuilder` extrait aujourd’hui des `OBS-*` par regex dans les chaînes de source ; c’est du parsing, pas une relation garantie par le contrat. |
| `SourceReference` | `ref_id`, type, entité, FY, document/page/section, fiabilité/vérification | Provenance structurée | Source → portée documentaire | Ne porte ni code financier ni relation conceptuelle/requirement. |
| `PageRecord` / `DocumentChunk` | PageRecord inclut méthode, qualité, OCR engine/version/langue/DPI, confiance OCR moyenne, ratio de mots de faible confiance et revue ; les chunks propagent qualité/méthode/revue | Mesures d’ingestion par document/page ; score OCR distinct du score de langue | Page OCR → document/page et état de revue | La confiance OCR numérique ne traverse pas actuellement les modèles chunk/retrieval jusqu’à `PassageEvidence`/`CoverageEvidence`. Le lien observation ↔ page doit aussi être explicite et vérifié. |
| `FinancialContext` | `EvidenceReference.metric_code`, entité/FY, `period_role`, IDs d’observations sources, source métrique ; `FinancialValueReference.metric_code`, provenance et statuts ; listes d’IDs gap/contradiction | Projection allow-listée pour génération, pas le magasin primaire QA | Code et provenance par preuve/valeur ; primaire/comparatif dans le contexte | Pas de `concept_key` ni lien gap/contradiction → exigence. Le ContextBuilder n’est pas la source de relation pour QuestionCoverage. |
| `CoverageEvidence` et adaptateur 5.4.11 | Modèle prévu pour famille, code/concept, entité/FY, statuts, liens d’exigence et IDs reliés | Vue sans montant ni texte libre | Correspondances typées lorsqu’elles sont renseignées | L’adaptateur préserve les codes des observations/métriques et certains liens passage/constat, mais omet les périodes primaires, les sources des métriques, les IDs sources des contradictions et la portée des gaps. Entité/FY vides sont actuellement traités comme non restrictifs par la règle de portée. |

### Détails de l’origine des codes

`Observation.metric_code` est chargé depuis le CSV normalisé qui a déjà associé un libellé source à un code canonique. Il est accompagné de `reported_label`, `source_document_id`, page, section et statuts. Ce lien est fiable sous réserve de l’état de vérification de l’observation ; ce n’est pas une valeur littéralement présente dans le PDF.

`MetricRecord.metric_code` et ses IDs d’entrées viennent du Financial Engine. C’est une relation calculée traçable, pas une observation publiée. Ses IDs numérateur/dénominateur sont assez précis pour joindre les FY des observations sources, mais l’adaptateur QuestionCoverage ne les transporte pas aujourd’hui.

## 3. Analyse individuelle des cinq écarts

| Scénario | Relation attendue par l’oracle | Données de preuve dans l’inventaire 5.4.10 | Ce qui existe ailleurs | Diagnostic et risque d’un raccourci |
|---|---|---|---|---|
| `QC-SINGLE-METRIC-FR-001` | `synthetic_revenue` → observation 2024 d’entité synthétique | Entité, exercice, famille et statut, mais aucun `metric_code` ou `concept_key` | Le classificateur FR reconnaît le concept de production `revenue` et ses codes d’observation. Un vrai `ObservationEvidence` porte `metric_code`; l’adaptateur QA sait le lire. | Deux éléments distincts manquent à l’évaluation : l’inventaire n’expose pas le code, et l’oracle utilise `synthetic_revenue`, clé absente du catalogue de production. Une fixture synthétique indépendante doit documenter le mapping de test vers le code réel ; l’ID `REV` est interdit comme source. |
| `QC-MULTI-METRIC-FR-002` | Revenue et résultat net reliés chacun à une observation distincte | Deux observations même entité/FY/famille ; codes et concepts absents | `ClassifiedIntent` reconnaît `revenue` et `net_income` et expose leurs codes d’observation ; les `ObservationEvidence` réels portent les codes respectifs. | La portée seule ne départage pas les deux observations. Les deux clés oracle `synthetic_revenue` / `synthetic_net_income` sont aussi spécifiques au jeu. Relier les deux observations à chaque exigence ou apparier par ordre/ID créerait des faux positifs. Il faut un binding de fixture indépendant, puis un code exact par concept. |
| `QC-COMPARISON-FR-003` | `synthetic_margin` → métriques 2023, 2024 et changement | Trois preuves de métrique et exercices ; aucun code/concept | Le classificateur voit « marge » comme ambigu et propose des candidats connus (`ebitda_margin`, `operating_margin`, `net_margin`). Le catalogue ne contient pas `synthetic_margin`. | Ce n’est pas réparable par les métadonnées de portée seules. L’oracle a une décomposition « complete » alors que le classificateur de production reste ambigu ; cette différence est sémantique. Choisir l’un des types de marge parce qu’il est disponible serait un faux lien. Le concept synthétique devrait avoir une définition source indépendante, sinon le moteur conserve `undetermined`. |
| `QC-CAUSAL-FR-004` | Exigence de changement synthétique sur FY2023–2024 et exigence de cause FY2024 ; le changement est répondable et la cause bloquée par un gap exact | Le gap porte un `requirement_key` synthétique pour la cause. La métrique de changement n’a ni code ni concept. | `MetricEvidence` réel porte un code et des IDs d’observations d’entrée. `MissingInformationRecord` réel n’a pas `requirement_key`, concept ou cible d’exigence. Le classificateur détecte la causalité et seulement FY2024 ; QuestionCoverage ne reçoit pas le plan de routage. | L’adaptateur de référence peut lier le gap grâce à une clé synthétique explicite, mais le contrat QA courant ne porte pas ce lien. Le code ne relie pas le changement au concept oracle. De plus, le besoin d’inclure FY2023 est implicite dans « évolué en 2024 » : le routeur actuel ne garantit N-1 ici, car l’intent est classé `financial_trend`, alors que son extension N-1 ne vise que `cross_source_analysis`. Ne pas inventer cette période ni une cause. |
| `QC-SINGLE-METRIC-EN-012` | `synthetic_revenue` → observation 2024 | Entité, période et statut seulement ; code absent | Le classificateur appliqué à l’anglais brut ne résout pas `revenue`. Le glossaire v1 relie `revenue`/`sales` au concept de production `revenue` avec statut `contextual`; Multilingual QA enrichit la requête avant classification. L’observation QA réelle porte un `metric_code`. | Le test direct ne passe ni `MultilingualQAResult` ni l’origine de l’expansion à QuestionCoverage. Il manque aussi un mapping externe entre le concept oracle `synthetic_revenue` et la clé de production. Le glossaire peut fournir un candidat, pas une équivalence comptable automatique. |

La mention « `synthetic_*` » provient des annotations du jeu ; ces clés ne sont pas des concepts de production. Les métadonnées source de l’inventaire ne suffisent pas à retrouver les observations cibles. Les IDs synthétiques et les annotations attendues ne doivent pas être utilisés pour entraîner l’adaptateur.

## 4. Relations déjà démontrables et relations manquantes

### Démontrables sans nouvelle relation stockée

- Un code d’observation demandé peut être confronté exactement à `ObservationEvidence.metric_code`, avec `entity_id`, FY, statut et famille.
- Un code calculé demandé peut être confronté à `MetricEvidence.metric_code`, avec entité, période et qualité.
- `MetricEvidence.numerator_observation_ids` et `denominator_observation_ids` relient une métrique aux observations sources ; leurs FY peuvent être vérifiés en joignant les IDs au paquet.
- Un passage et un constat analytique exposent déjà des IDs d’observations liés ; ces liens sont structurés et peuvent être préservés.
- La provenance et le rôle primaire/comparatif existent dans `ObservationEvidence`, `PassageEvidence` et `FinancialContext`, même si l’adaptateur QuestionCoverage en perd une partie.
- Le glossaire multilingue fournit des concepts candidats versionnés et des avertissements de mapping.

### Non démontrées par les contrats actuels

- Plusieurs codes d’un `MetricConceptRef` représentent-ils le concept directement, ses composantes, un proxy, un taux de variation ou un contexte ? La liste seule ne le dit pas pour chaque code.
- Une observation dans la colonne comparative est-elle autorisée pour répondre à une question demandant une publication primaire ? Le rôle existe en amont, mais est perdu dans `CoverageEvidence`.
- Quel concept, quelle entité et quelle exigence une lacune bloque-t-elle ? `MissingInformationRecord` ne donne pas ces cibles.
- Quelles observations exactes sont les deux sources d’une contradiction ? Le contrat conserve du texte, et le contexte les extrait par regex.
- Quelle période de comparaison est requise lorsqu’une question ne donne que l’année terminale ? L’oracle 5.4.10 et le routage ne coïncident pas systématiquement.
- Quelle correspondance bilingue est retenue et avec quelle réserve ? `MultilingualQAResult` conserve concept keys et avertissements, mais le statut par binding n’est pas porté dans `ClassifiedIntent`/QuestionCoverage.
- Quel score OCR numérique ou quelle qualité de page soutient une exigence OCR ? Ces mesures existent en amont de l’ingestion, mais ne sont pas propagées jusqu’à `PassageEvidence`.

## 5. Impacts et risques architecturaux

1. **Duplication du catalogue.** `_REFERENCE_CLASSIFIER` dans QuestionCoverage est un sous-ensemble local de la table de codes du classificateur. Les deux listes peuvent diverger. Une API catalogue versionnée doit devenir la source commune.
2. **Codes aplatis.** La réunion de `requested_observation_codes` de plusieurs concepts ne suffit pas à associer chaque code à chaque exigence. La résolution doit consulter la référence de chaque concept séparément.
3. **Période inconnue traitée comme joker.** `in_scope` accepte actuellement une preuve sans entité/période renseignée comme non exclue. Une prochaine version doit distinguer explicitement portée héritée, globale et inconnue, et refuser un match exact si elle est inconnue.
4. **Perte du statut primaire/comparatif.** L’adaptateur classe toute observation structurée en `primary_observation`, sans préserver `is_primary_source`. Il pourrait donc brouiller publication primaire et donnée comparative si la règle est utilisée sans correction.
5. **Métriques et périodes.** `MetricEvidence` expose une FY d’ancrage et des observations sources ; l’adaptateur de couverture perd les relations aux entrées. Les années de formule doivent être vérifiées par jointure d’IDs, non supposées égales au seul FY de sortie.
6. **Gaps trop généraux.** `gap_category` et l’année seule ne suffisent pas toujours à prouver le concept, l’entité et la sous-question bloquée. Les règles de catégorie ne doivent pas devenir une allow-list de blocage universelle.
7. **Contradictions depuis des chaînes.** Le parsing regex de `source_a`/`source_b` peut récupérer des IDs, mais il n’est pas couvert par le contrat comme relation. Une structure de source ID explicite est nécessaire.
8. **Bilinguisme et référentiel.** Les alias de glossaire peuvent être contextuels ou ambigus. En l’absence de mapping status exact, une expansion de query ne doit jamais confirmer seule un concept.
9. **OCR.** `ocr_mean_confidence` et qualité existent dans `PageRecord`, alors que le graphe retrieval se limite à méthode/qualité partielle/revue. Ne pas inventer un score ni déduire une mauvaise valeur d’un seul booléen `needs_human_review`.

## 6. Architecture cible et migration recommandée

Le modèle complet et les contrats proposés sont décrits dans [typed-evidence-mapping-design.md](typed-evidence-mapping-design.md). En synthèse :

1. Publier une version du catalogue concept/code et une API de lecture par `concept_key`, sans changer l’intent V1.
2. Créer un sidecar `EvidenceConceptLink` depuis les codes exacts, rôles et portées des preuves.
3. Créer à la résolution un `RequirementEvidenceRelation` distinct (`supports`, `blocks`, `contradicts`, `candidate_only`) avec règle et contrôle de scope.
4. Pour les gaps, renseigner une portée cible et la règle qui les a créés ; pour les contradictions, émettre leurs `source_evidence_ids` depuis les objets effectivement comparés.
5. Envelopper `MultilingualQAResult` sans perdre langue, version du glossaire, concepts retenus/suspendus et avertissements.
6. Ajouter à la vue de couverture le rôle primaire/comparatif, les IDs sources de métriques et des états explicites de portée inconnue.
7. Faire tourner le moteur en shadow et garder les issues QA, le résolveur V2 et le pipeline inchangés.

Le sidecar peut évoluer indépendamment des contrats V1/V2. Si un futur ajout dans `EvidencePackage` est préféré, ses champs devront être optionnels, versionnés dans la sérialisation et testés contre les consommateurs historiques avant toute intégration.

## 7. Critères d’acceptation de la prochaine phase

- Une fixture synthétique d’entrées typées indépendante de l’oracle, sans copier ses `supporting_evidence_ids` dans le moteur.
- Un mapping de concept exact par observation/calcul avec une règle, une origine, un rôle et une version identifiables.
- Tests de multi-concept qui prouvent l’absence de croisements de codes aplatis.
- Tests négatifs même période/autre concept, bon concept/mauvaise entité, mauvais FY, comparatif utilisé comme primaire, composante présentée comme métrique résultat et proxy présenté comme équivalence.
- Tests de métriques calculées utilisant leurs source observation IDs pour confirmer les périodes de formule.
- Tests de gaps liés au mauvais concept, à la mauvaise période ou mauvaise exigence ; une catégorie de gap seule ne bloque pas.
- Tests de contradiction avec deux sources exactes ; elle ne sert pas de cause ni de preuve d’absence.
- Tests bilingues qui conservent version et réserve du glossaire ; mapping `ambiguous` ou hors référentiel suspendu.
- Tests d’entité/période `unknown` qui ne deviennent pas des jokers.
- B14/B18 ne deviennent pas des abstentions sans lien explicite et provenance OCR/unité adéquate.
- Oracle 5.4.10 inchangé ; précision des liens mesurée séparément du rappel ; **zéro faux positif d’abstention** obligatoire.
- Aucun effet sur les verdicts Financial QA ou V2 en mode shadow.

## 8. Vérifications d’audit

Audit documentaire en lecture seule. Aucun test fonctionnel ni benchmark Ollama n’a été lancé.

Une empreinte initiale a été capturée avant la rédaction des documents pour **209 fichiers** : modules Python des composants examinés, données `data/raw/` et `data/processed/`, et fixture `tests/fixtures/question_coverage_reference.json`. Elle a été comparée après création des deux documents : **209/209 identiques**.

Aucun module de production, contrat, prompt, calcul, donnée financière historique ou annotation du dataset n’a été modifié. Seuls les deux documents de cette phase ont été créés.

## 9. Recommandation

La plupart des relations simples concept → observation ou métrique calculée peuvent être dérivées des structures déjà présentes, sous contrôle du catalogue et des portées. Il n’est pas nécessaire d’ajouter un concept à chaque preuve si son `metric_code` est présent et vérifié.

Il faut cependant une relation latérale auditable pour distinguer code, rôle, portée et origine, puis un lien séparé entre la preuve et l’exigence. Les gaps et contradictions nécessitent des cibles/source IDs explicites ; les données OCR et le statut primaire/comparatif doivent survivre à l’adaptateur. Les cas purement synthétiques sans métadonnées typées doivent rester non résolus tant qu’une source de fixture indépendante ne démontre pas le mapping.

La Phase 5.4.12 s’arrête à l’audit et à la conception. Elle ne change ni l’engine QuestionCoverage, ni Financial QA V1/V2, ni le dataset de référence, et n’émet aucune autorisation d’abstention.
