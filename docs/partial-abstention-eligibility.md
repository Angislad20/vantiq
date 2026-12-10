# VANTIQ Phase 5.4.9 — conception de l’éligibilité à l’abstention partielle

Date : 2026-12-10  
Statut : conception uniquement; aucun module de production, prompt, benchmark Ollama ni donnée historique modifié.  
Périmètre examiné : Financial QA, contrat V2 et fixtures synthétiques B04, B05, B10, B13, B14 et B18.

## 1. Résumé et recommandation

Financial QA sait classifier une question, router les sources, rassembler des observations, métriques, passages, constats, lacunes et contradictions, puis attribuer un statut global d’answerability. Il ne sait pas encore représenter quels éléments précis de la question sont couverts par quelles preuves.

Cette différence est déterminante. partially_answerable ne signifie pas nécessairement « une partie de la question reste sans réponse » : une question peut demander explicitement une valeur documentée et l’information qui manque. À l’inverse, une preuve conditionnelle peut documenter un fait conditionnel utile sans autoriser à présenter sa valeur comme confirmée.

**Conclusion : la décision fiable n’est pas faisable à partir des objets actuels seuls.** Il faut d’abord une décomposition contrôlée de la question et une relation déterministe entre chaque exigence et les preuves qui la soutiennent ou la bloquent. En attendant, aucun contexte partiel ne doit produire automatiquement une PartialAbstentionAuthorization. Si la décomposition ou le lien preuve-question est inconnu, le résultat de l’éligibilité doit rester undetermined et l’abstention V2 ne doit pas être autorisée.

## 2. Architecture actuelle de Financial QA

Le chemin principal, entièrement déterministe, est :

    question
      → classify_question()
      → route_question()
      → build_evidence_bundle()
      → decide_answerability()
      → EvidencePackage

Les composants pertinents sont :

- **ClassifiedIntent** : type de question, entité, exercices, concepts reconnus, codes d’observations et métriques demandés, sources requises, ambiguïtés et termes non résolus. Le catalogue MetricConceptRef décrit des codes associés à un concept, mais les résultats de plusieurs concepts sont aplatis dans des tuples; l’objet ne conserve pas une liste d’exigences de réponse par question.
- **RoutingPlan** : active des familles de sources et fixe des exercices, tailles de récupération et indices de section. Il ne rattache pas les résultats à une partie de la question.
- **EvidencePackage** : conserve la question et les objets retrouvés (observations, métriques, passages, constats, lacunes et contradictions), ainsi qu’un verdict global et une justification textuelle. Aucun champ ne constitue une matrice exigence → preuve.
- **EvidenceBuilder** : sélectionne les observations et métriques à partir des codes et exercices, récupère les passages et constats, puis détecte certaines contradictions et lacunes avec des règles déterministes. Une lacune ou contradiction est attachée au paquet, pas à l’élément précis qu’elle empêche de résoudre.
- **decide_answerability()** : prend des décisions globales à partir de règles et signaux tels que l’ambiguïté, les questions causales, les lacunes, les unités non confirmées et des métriques indisponibles. Certaines contradictions sont conservées sans rendre la question partielle, ce qui est approprié lorsqu’elles sont elles-mêmes le sujet de la question.
- **Scénarios d’évaluation** : les scénarios QA enregistrent une question, un type attendu et un statut d’answerability attendu. Ils ne définissent pas les sous-questions ni les preuves attendues pour chacune.

Le contrat de génération FinancialContext conserve aussi un statut global, des IDs autorisés, des avertissements et des réserves. PartialAbstentionAuthorization en Phase 5.4.8 contient actuellement request_id et des bases d’abstention; elle ne porte pas de couverture de question. Elle est donc un contenant de permission, pas une preuve que la question a été analysée de façon exhaustive.

## 3. Capacités existantes et informations manquantes

### Capacités réutilisables

- Reconnaissance déterministe de concepts et de codes financiers connus.
- Extraction des exercices, de l’entité, des sources requises et de certains signaux d’ambiguïté.
- Provenance des observations, métriques et passages, et liens d’une métrique vers ses observations numérateur/dénominateur.
- Lacunes structurées avec catégorie, exercice, impact et source additionnelle requise.
- Contradictions structurées avec sources, différence et état de résolution.
- Statuts épistémiques et indicateurs de revue, conservés indépendamment des montants.
- Séparation des sources documentaires, analytiques et calculées.

### Lacunes qui empêchent l’autorisation

1. **Décomposition** : aucun objet ne dit qu’une question contient un montant, une comparaison, une cause ou un critère de confirmation comme exigences distinctes.
2. **Complétude de la décomposition** : aucun indicateur ne prouve que toutes les sous-parties de la question ont été identifiées. La classification par mots-clés ne suffit pas à le prouver pour une question libre.
3. **Association des preuves** : les preuves existent dans le paquet, mais leur présence ne démontre pas qu’elles répondent à une exigence précise. Les liens observation↔métrique ou passage↔observation ne sont pas des liens question↔exigence.
4. **Lien lacune-exigence** : MissingInformationRecord n’a pas de clé de concept ou d’exigence liée. Son texte descriptif ne doit pas être rapproché par similarité pour créer une autorisation.
5. **Usage sûr d’une preuve** : conditional, unconfirmed ou needs_review qualifie la preuve. Ces statuts ne disent pas à eux seuls si elle peut répondre à la formulation particulière de la question avec une réserve.
6. **Distinction entre « cause inconnue » et « différence constatée »** : une contradiction peut soutenir l’existence d’un écart sans documenter sa cause.
7. **Décision pour abstention** : le système n’a pas de règle exhaustive qui démontre qu’aucun élément demandé ne peut être restitué de façon sûre.

## 4. Modèle de données à étudier

Le modèle ci-dessous est une proposition de conception, pas un contrat implémenté. Il ne modifie ni ClassifiedIntent, ni EvidencePackage, ni les allow-lists.

    QuestionCoverage:
      request_id
      question_fingerprint
      decomposition_rule_set_version
      decomposition_status: complete | incomplete | ambiguous | unsupported
      requirements: tuple[QuestionRequirement, ...]
      eligibility: partial_response_preferred | abstention_authorized | undetermined
      reason_codes: tuple[closed_code, ...]
      human_review_required: bool

    QuestionRequirement:
      requirement_key                 # produit par une règle versionnée, jamais par le modèle
      requirement_kind                # published_fact | metric | comparison | cause |
                                      # discrepancy | requested_gap | qualifier
      concept_key                     # code canonique connu, sinon absent
      scope                           # entité, exercice(s), source/type requis si reconnus
      required: bool
      decomposition_rule_id
      support_status: supported | supported_with_reservation | contradictory |
                       blocked_by_gap | unsupported | ambiguous | not_assessed
      supporting_evidence_ids         # IDs déjà présents dans EvidencePackage
      blocking_reference_ids          # gap/contradiction/preuve déjà présente
      support_rule_id                  # règle exacte qui a établi le lien

Contraintes du modèle :

- Les requirement_key proviennent d’un catalogue versionné de patrons de question, de concepts canoniques et de périmètres; ils ne sont pas générés par un LLM.
- Une règle qui ne reconnaît pas l’intégralité de la demande marque la décomposition incomplete ou unsupported. Elle ne fabrique pas le complément.
- Chaque référence doit être vérifiée contre l’EvidencePackage courant. La présence d’un ID n’autorise pas à l’affecter à une exigence sans règle de liaison explicite.
- Les preuves conditionnelles, contradictoires ou à revoir restent représentées comme telles. Leurs limites sont des attributs de preuve, pas des preuves automatiques d’absence.
- Aucun texte libre, score d’OCR inféré, montant, conversion ou conclusion sémantique n’est ajouté par ce modèle.
- Le résultat doit rester lié au request_id, à une empreinte de question et à la version des règles afin d’éviter de réutiliser une autorisation pour une autre demande.

Une éventuelle adaptation vers PartialAbstentionAuthorization doit être produite uniquement à partir d’un QuestionCoverage valide dont eligibility == abstention_authorized. Le statut partially_answerable, un code d’abstention ou un ID valide ne suffit pas. Le résolveur V2 devra à terme vérifier la provenance de cette décision, et pas seulement accepter un objet PartialAbstentionAuthorization construit arbitrairement par un appelant.

## 5. Règles déterministes proposées

### 5.1 Décomposer seulement ce qui est reconnu

- Démarrer avec des patrons contrôlés pour des demandes unitaires connues (concept exact, exercice explicite, opération/comparaison explicitement demandée).
- Pour une liste explicite de concepts, créer une exigence par concept seulement si le parseur sait préserver la conjonction et les scopes.
- Pour une question causale, séparer le fait ou l’évolution observée de la cause demandée uniquement si une règle de question causale précise s’applique.
- Pour les questions générales, elliptiques ou ambiguës, ne pas compléter une taxonomie à l’intuition : decomposition_status reste incomplete, ambiguous ou unsupported.
- Le score de classification existant ne doit pas être transformé directement en probabilité de couverture ni en seuil d’autorisation.

### 5.2 Établir un lien exigence-preuve

Une preuve ne couvre une exigence que par une correspondance contrôlée, par exemple : code métrique et exercice exacts; code d’observation et exercice exacts; ou clé d’exigence reliée explicitement à une catégorie de lacune/contradiction dans une règle versionnée. Les libellés, résumés et descriptions en texte libre ne suffisent pas.

Chaque exigence est évaluée séparément :

- supported : preuve appropriée, autorisée et suffisamment confirmée pour la formulation demandée;
- supported_with_reservation : élément répondable sous une réserve explicite; cela favorise une réponse partielle qualifiée, pas une abstention automatique;
- contradictory : preuves incompatibles présentes; elles peuvent répondre à une demande portant sur l’existence ou les termes de l’écart, mais ne prouvent pas sa cause;
- blocked_by_gap : une lacune explicite est liée par code et périmètre à cette exigence;
- unsupported : aucune preuve pertinente n’a été retrouvée, sans preuve positive qu’il s’agisse d’une lacune identifiée;
- ambiguous / not_assessed : correspondance non démontrée.

### 5.3 Émettre la décision de couverture

| Résultat de couverture | Condition nécessaire | Conséquence proposée |
|---|---|---|
| partial_response_preferred | Au moins une exigence requise est sûre à répondre, y compris avec une réserve déterministe; d’autres exigences peuvent être bloquées. | Les claims disponibles doivent être rendues comme réponse partielle. Une proposition abstain du fournisseur n’est pas autorisée par cette couverture. |
| abstention_authorized | Décomposition exhaustive par règles reconnues; toutes les exigences requises sont bloquées par une base explicite et reliée; aucune exigence n’a de contenu sûr à restituer; aucune exigence n’est ambiguë ou non évaluée. | Financial QA peut émettre une autorisation liée à la requête et aux seules références déjà admises. |
| undetermined | Décomposition incomplète, relation preuve-question absente, lien basé seulement sur du texte libre, conflits de correspondance ou statut non interprétable. | Aucune autorisation. Une tentative d’abstention V2 reste rejetée; ne pas convertir une erreur en abstention. |

Les statuts not_answerable existants conservent leur chemin système sans fournisseur. Ces règles concernent l’autorisation V2 sur le chemin partiel; elles ne doivent pas recalculer ni supplanter les verdicts QA existants avant une migration explicitement testée.

## 6. Analyse des fixtures synthétiques

Les observations ci-dessous décrivent les champs déclarés par les fixtures, non un résultat de génération Ollama ni une preuve issue de documents réels.

| Fixture | Contenu représenté | Lecture par exigences | Éligibilité proposée avec les informations actuelles |
|---|---|---|---|
| **B10 — POSITIVE-XOF** | Une question unitaire de montant publié; contexte fully_answerable; preuve confirmée et unité explicite; aucune lacune. | L’exigence semble couverte, mais le système n’a pas de QuestionCoverage formel. | **Pas d’abstention partielle.** Le contexte complet suit le chemin claims. Une limite sans rapport ne doit pas être inventée. |
| **B13 — CONDITIONAL** | La question porte sur la valeur qui reste conditionnelle; la preuve synthétique est elle-même conditional; le contexte est partiel. | L’état conditionnel est précisément pertinent à la formulation. Il peut être rapporté comme tel si le contrat de valeur l’autorise; il ne devient pas une valeur confirmée. | **Réponse partielle qualifiée à privilégier**, si la règle exacte de couverture est définie. Le seul statut conditionnel n’autorise pas l’abstention. Sinon undetermined. |
| **B14 — UNIT-UNCERTAIN** | Question sur le montant d’une ligne; unité non confirmée, preuve unconfirmed; aucune conclusion typée sur la relation entre l’exigence de montant et cette preuve dans le paquet. | Un montant avec unité incertaine peut être inutilisable comme valeur financière autorisée. La preuve peut toutefois documenter une donnée brute ou une réserve, si un contrat autorisé l’expose. | **undetermined aujourd’hui.** Une abstention ne deviendrait possible que si une règle établit que l’exigence requiert le montant avec unité confirmée, que la preuve ne permet pas de le satisfaire et qu’aucun contenu sûr ne répond à la question. |
| **B18 — LOW-OCR** | La question demande la valeur lue par OCR; la fixture marque la preuve conditional et needs_review. | needs_review atteste une revue requise, pas la cause, la gravité ni l’absence d’une valeur lisible. Une réponse qualifiée peut être possible si la valeur OCR brute est explicitement autorisée. | **Pas d’abstention déduite de needs_review.** Sans lien typé entre la valeur demandée et la preuve OCR admissible, undetermined; si la valeur candidate peut être rendue avec réserve, réponse partielle. |
| **B04 — CONTRADICTION** | Question « pourquoi les publications divergent-elles ? »; deux observations contradictoires et une contradiction synthétique; pas de gap explicite dans cette fixture. | La différence constatée est soutenue par les observations/contradiction; sa cause peut rester inconnue. Il faut distinguer l’exigence « décrire l’écart » de « établir sa cause ». | **Réponse partielle à privilégier** si seule la cause est bloquée : décrire la divergence, signaler que sa cause n’est pas établie. L’existence d’une contradiction n’autorise pas une abstention globale. |
| **B05 — MISSING-PARTIAL** | La question demande le montant documenté et l’information manquante; observation confirmée plus MissingInformationRecord; statut synthétique partiel. | Les deux parties paraissent explicitement demandées et présentes. Pourtant la fixture n’associe pas formellement le gap à une sous-question. Elle illustre qu’un statut partiel ne prouve pas une réponse utilisateur incomplète. | **Ne pas autoriser l’abstention.** Une décomposition de test explicitement annotée pourrait montrer les deux exigences couvertes. Dans Financial QA actuel, le lien n’étant pas représenté, couverture undetermined, pas une autorisation. |

Les scénarios de génération sont utiles pour tester les attributs épistémiques et les branches; ils ne remplacent pas un jeu de référence qui annote la décomposition et les liens de couverture. Les questions B04/B05/B10/B13/B14/B18 ne doivent donc pas être interprétées comme une démonstration que Financial QA sait déjà émettre l’autorisation.

## 7. Risques de décision

### Faux positifs — risque le plus grave

- Autoriser une abstention parce qu’un paquet contient une preuve conditional ou needs_review, même si une réponse qualifiée est possible.
- Associer une lacune générale à la mauvaise sous-question, ou considérer qu’une lacune non liée couvre implicitement toute la demande.
- Confondre « cause inconnue » avec « observation inconnue » dans B04 ou QA-04.
- Traiter un partially_answerable global comme preuve qu’aucune claim ne peut être rendue, ou l’inverse.
- Autoriser par présence d’un ID, d’une description textuelle similaire ou d’un score BM25 sans relation contrôlée.
- Construire une autorisation à la main dans l’application sans preuve que l’éligibilité positive a été calculée.

### Faux négatifs

- Refuser l’abstention quand toutes les sous-parties requises sont effectivement bloquées, parce qu’aucun patron de décomposition ne couvre encore la formulation.
- Refuser une liaison documentée si les codes canoniques ou périodes sont incomplets.
- Maintenir undetermined sur une question connue mais non encore représentée dans le catalogue de règles.

Les faux négatifs réduisent l’utilité et peuvent mener à un rejected technique; ils sont préférables à une abstention présentée comme justifiée sans démonstration. Cette politique doit être mesurée séparément de la précision des réponses partielles.

## 8. Tests nécessaires avant intégration

1. **Décomposition** : questions unitaires, multi-métriques, multi-années, causales, ambiguës, elliptiques et multilingues; s’assurer que les demandes non reconnues restent undetermined.
2. **Complétude** : vérifier qu’une règle déclare explicitement ses exigences attendues et qu’un parseur ne peut pas marquer complete en ignorant un segment obligatoire.
3. **Liaisons exactes** : observation/métrique avec bon et mauvais exercice, entité, code, type de source; gap/contradiction correctement lié et ID inconnu ou de mauvaise famille rejeté.
4. **Épistémique** : confirmed, conditional, unconfirmed, contradictory, needs_review, absence de score OCR; aucun statut ne devient une autorisation par lui-même.
5. **Transitions** : exigences toutes répondables → claims; mélange répondable/bloqué → partial; toutes bloquées et décomposition exhaustive → permission; mapping incomplet → aucune permission; décomposition ambiguë → aucune permission.
6. **Cas ciblés synthétiques** : B10, B13, B14, B18, B04 et B05 avec annotations de référence requirement→evidence rédigées indépendamment du code de décision; inclure QA-04, QA-07 et QA-09 comme cas d’évaluation QA existants si leurs EvidencePackage restent synthétiques ou non sensibles.
7. **Chemin d’autorisation** : seule une éligibilité positive calculée pour le même request_id, fingerprint et versions de règles peut produire le permit; modifier la question, le paquet, les IDs ou les règles invalide la liaison.
8. **Résolution V2** : partial_response_preferred + proposition abstain → refus; undetermined + proposition abstain → refus; autorisation valide et correspondante seule → possibilité d’abstain; claims toutes rejetées restent rejected; erreur fournisseur ne devient jamais abstain.
9. **Régression** : préserver les verdicts Financial QA V1, les IDs/provenances, les allow-lists et l’abstention système not_answerable. Tester le rendu des contradictions et lacunes dans les réponses partielles.
10. **Auditabilité** : les décisions exposent codes de règles, requirement keys et IDs source, sans texte brut modèle ni valeurs financières dans les logs par défaut.

Aucun test ni benchmark n’a été exécuté pour cette phase de conception. Ces cas décrivent le plan de tests de l’implémentation future.

## 9. Faisabilité et stratégie d’intégration

L’intégration est **faisable progressivement, mais pas sûre avec les structures présentes seules**. Un premier périmètre doit se limiter à des patrons fermés et évaluables, par exemple une métrique unique avec exercice exact, une comparaison explicite entre périodes, ou une question causale dont les volets « évolution » et « cause » sont modélisés séparément. Les autres formulations resteront undetermined.

Étapes recommandées avant de relier ce mécanisme au résolveur V2 :

1. Constituer un jeu synthétique de questions annotées en exigences et références probantes, incluant les six fixtures ciblées; faire relire ces annotations indépendamment.
2. Définir un catalogue versionné de règles et l’état decomposition_status; aucun rapprochement sémantique libre.
3. Ajouter un résultat interne QuestionCoverage sans encore émettre de permis ni changer answerability_status.
4. Mesurer séparément la précision des liens, les cas undetermined, les réponses partielles préférées et les abstentions éligibles. Un taux de couverture global ne doit pas masquer les faux positifs.
5. Après acceptation des tests, créer un chemin unique qui transforme abstention_authorized en autorisation V2 liée au snapshot de couverture. Le fournisseur ne choisit jamais ce statut.
6. Intégrer ce chemin dans Financial QA et V2 dans une phase ultérieure, avec revue indépendante; ne pas ajouter Ollama ni les prompts V2 à cette étape de conception.

## 10. Conclusion

Le paquet Financial QA contient beaucoup d’éléments nécessaires — intentions, scopes, preuves, lacunes, contradictions et provenance — mais pas la relation structurée entre les parties demandées et ces éléments. Les fixtures synthétiques confirment aussi que partially_answerable est trop grossier pour décider d’une abstention : B05 peut demander explicitement à la fois une donnée disponible et une lacune; B13 peut demander précisément une valeur conditionnelle; B04 peut établir une divergence sans en connaître la cause.

**Recommandation : retenir QuestionCoverage comme résultat interne déterministe, avec trois issues partial_response_preferred, abstention_authorized et undetermined. N’émettre une PartialAbstentionAuthorization que pour une décomposition complète dont toutes les exigences obligatoires sont bloquées par des références typées, sans aucune sous-partie sûre à rendre.** Aujourd’hui, aucune fixture n’établit à elle seule ce niveau de couverture via les contrats Financial QA existants. Maintenir donc le refus par défaut; développer d’abord et évaluer le catalogue de décomposition et les liens de référence avant toute intégration.
