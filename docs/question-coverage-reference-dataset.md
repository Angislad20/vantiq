# VANTIQ Phase 5.4.10 — jeu de référence QuestionCoverage

Date : 2026-12-10  
Version du jeu : 1.0.0  
Statut : données de référence synthétiques uniquement; aucune intégration de production.

## 1. Objectif et périmètre

Le jeu de référence sert à évaluer, avant tout développement, deux décisions séparées :

1. quelles exigences atomiques une question contient;
2. quelles preuves autorisées répondent à chaque exigence ou la bloquent.

Il fournit un oracle lisible par machine pour la future couverture QuestionCoverage. Les annotations sont rédigées indépendamment de tout code futur de décomposition ou de décision. Aucun LLM n’a produit ces annotations.

Le fichier exploitable est [question_coverage_reference.json](../tests/fixtures/question_coverage_reference.json). Il contient les scénarios, les exigences annotées, les références attendues, les inventaires de preuves synthétiques par scénario et des groupes de contrôles positifs/négatifs.

Le fichier ne contient aucun montant, valeur financière, extrait de document, donnée d’entreprise réelle, ni nom de document source réel. Les six scénarios B04, B05, B10, B13, B14 et B18 sont référencés par leur identifiant de fixture existant; leurs valeurs synthétiques n’ont pas été recopiées.

## 2. Composition du jeu

Le jeu rassemble 20 scénarios et 24 exigences :

- **6 scénarios existants référencés** : B04, B05, B10, B13, B14 et B18.
- **14 cas synthétiques ajoutés** : métrique simple, plusieurs métriques, comparaison de deux exercices, question causale, ambiguïté, question elliptique, concept inconnu, demande explicite d’information manquante, question sur une contradiction, preuve conditionnelle, métadonnée de revue OCR, question anglaise et deux abstentions strictement justifiées.
- **Langues** : 18 questions en français et 2 en anglais.
- **Exigences** : chaque élément demandé possède un requirement_key stable, son type, son concept éventuel, son périmètre, son statut attendu et ses références.

### Répartition des issues attendues

| Issue | Scénarios | Signification dans ce jeu |
|---|---:|---|
| partial_response_preferred | 13 | Préférer une réponse ancrée aux preuves à une abstention. La couverture finale peut être complète, complète avec réserve ou partielle; le champ response_coverage la précise. |
| abstention_authorized | 2 | Toute exigence obligatoire est bloquée par une référence typée et aucune partie sûre de la réponse ne reste. |
| undetermined | 5 | Décomposition ambiguë/incomplète/non reconnue ou relation question-preuve non démontrée; aucune autorisation n’est émise. |

La répartition des décompositions est de 17 complete, 1 ambiguous, 1 incomplete et 1 unsupported. La couverture de réponse attendue est : 7 complete, 4 complete_with_reservation, 2 partial, 2 none et 5 not_assessable.

## 3. Format des annotations

Chaque scénario contient :

- question_id, question, langue et éventuellement source_fixture_id;
- verdict QA de fixture, conservé séparément de l’issue de couverture;
- decomposition_status;
- une liste ordonnée d’exigences obligatoires;
- issue eligibility, reason_codes et justification;
- response_coverage, pour éviter de confondre une route sans abstention avec une réponse nécessairement incomplète.

Chaque exigence porte :

- requirement_key déterministe, de la forme question_id:Rxx;
- requirement_kind et concept_key éventuel;
- scope (entité synthétique, exercice(s), type de source);
- support_status;
- supporting_evidence_ids, candidate_evidence_ids et blocking_reference_ids;
- annotation_rule, qui explique la relation attendue.

Les preuves sont décrites dans evidence_inventories par identifiant, famille, période, statut épistémique, statut de vérification et usage autorisé. Les IDs candidats sont présents dans l’inventaire, mais ne sont pas considérés comme des liens acceptés. Aucun contenu ni montant n’est nécessaire pour évaluer les relations.

## 4. Règles d’annotation

1. **La décomposition précède la couverture.** Un concept ambigu, un suivi elliptique sans historique ou un concept inconnu reste ambiguous, incomplete ou unsupported.
2. **Pas de relation par simple ressemblance.** Une référence ne soutient ou ne bloque une exigence que si la règle d’annotation indique une correspondance de code, de période, de type de preuve ou une relation explicitement typée.
3. **Les preuves candidates ne sont pas des preuves utilisées.** Cela permet de tester si le code futur respecte l’écart entre pertinence possible et lien démontré.
4. **Les réserves sont conservées.** Une preuve conditional ou needs_review peut soutenir une réponse qualifiée quand la question porte précisément sur cet état; ces marqueurs ne suffisent jamais à autoriser une abstention.
5. **Une contradiction dépend de la demande.** Les preuves contradictoires peuvent répondre à « quelle divergence existe ? », mais pas établir à elles seules « pourquoi ? ».
6. **Une lacune peut être la réponse.** Si l’analyste demande explicitement quelle information manque, le MissingInformationRecord synthétique peut soutenir la réponse. La même lacune peut bloquer une demande de cause.
7. **Le statut QA global ne remplace pas la couverture.** B05 est intentionnellement un cas où le paquet est marqué partiel, alors que les deux éléments explicitement demandés sont représentés dans l’annotation.
8. **Abstention conservatrice.** abstention_authorized exige une décomposition complète, au moins une exigence obligatoire, un bloqueur typé pour chacune et aucune exigence sûre à restituer.
9. **Undetermined par défaut.** L’absence d’un mapping n’est pas une preuve d’absence documentaire. B14 et B18 conservent des références candidates sans inventer de bloqueur.

### Cas d’abstention autorisée

- **QC-ABSTAIN-UNIT-FR-013** : question univoque sur une valeur validée; l’unique candidate est explicitement non confirmée et à revoir; un gap synthétique typé et de même période documente l’absence de la validation exigée. Aucun montant ou token financier n’est autorisé.
- **QC-ABSTAIN-CAUSE-EN-014** : question anglaise demandant uniquement une cause documentée; un indicateur synthétique de variation existe, mais ne démontre pas une cause; un gap typé exact constate l’absence de documentation causale. La variation n’est pas utilisée comme preuve causale.

Ces deux cas ont été construits pour tester la règle stricte. Ils ne sont pas dérivés des seuls marqueurs conditional ou needs_review. Leurs IDs synthétiques et leur relation à l’exigence figurent explicitement dans l’inventaire. Aucun scénario existant B14 ou B18 n’a été requalifié artificiellement en abstention autorisée.

## 5. Cas couverts et contrôles difficiles

- Une métrique en français et son équivalent anglais.
- Deux métriques dans une même question, avec une preuve distincte par exigence.
- Une comparaison nécessitant les deux périodes et un indicateur de comparaison pré-calculé.
- Une question causale où le mouvement est soutenu mais la cause est bloquée par une lacune explicite : réponse partielle.
- Une marge ambiguë, une question elliptique sans contexte précédent et un concept inconnu : undetermined.
- Une demande explicite de lacune : le gap est la preuve qui répond à la question, et non un motif d’abstention.
- Une question portant sur une divergence : la contradiction peut être rapportée avec réserve.
- Une question portant sur l’état conditionnel ou le statut de revue : réponse qualifiée possible sans promouvoir la valeur.
- Des contrôles négatifs à l’abstention pour B05, B13, B18 et une question demandant directement le statut de revue OCR.

Le tableau issue_challenges du JSON associe, pour chacune des trois issues, des scénarios positifs à des contrôles négatifs dont les attributs sont volontairement proches. Il permet de tester les faux positifs, pas seulement de compter les cas réussis.

## 6. Contrôles de qualité effectués sur le jeu

La validation vérifie :

- unicité des 20 question_id et des 24 requirement_key;
- inventaire présent pour chaque scénario;
- résolution de tous les supporting, candidate et blocking IDs dans l’inventaire local au scénario;
- correspondance entre les groupes de scénarios positifs/négatifs et leur issue annotée;
- cohérence : une décomposition non complète reste undetermined;
- cohérence des abstentions : décomposition complète, aucune exigence sûre, couverture none, chaque exigence obligatoire bloquée par une référence typée;
- cohérence des contrôles de réponse : une issue non abstention préférée possède au moins une exigence soutenue ou soutenue avec réserve;
- absence de valeurs financières dans le fichier.

Les références B04/B05/B10/B13/B14/B18 ont été confrontées aux identifiants déterministes produits par les fixtures synthétiques existantes. Aucune donnée de corpus historique n’a été incluse.

## 7. Limites et cas volontairement indéterminés

- Ce jeu est petit et construit pour la couverture des règles; il ne mesure pas la fréquence des formulations dans les demandes réelles.
- Il ne prouve pas qu’un classificateur libre peut décomposer toutes les questions financières.
- Les annotations sont des cas de référence synthétiques, pas une preuve de qualité sémantique générale.
- B14 n’a pas de gap typé lié à la demande dans sa fixture source. La seule unité non confirmée ne suffit donc pas à authoriser l’abstention.
- B18 signale needs_review, mais la fixture source ne prouve pas à elle seule l’origine OCR, le texte lu ou la gravité du problème.
- Le cas B04 ne contient pas de cause ni de MissingInformationRecord spécifique; la référence ne fabrique pas de blocker pour la cause.
- Le vocabulaire partial_response_preferred choisit le chemin de réponse ancrée plutôt que l’abstention. Le niveau réel de complétude est séparé dans response_coverage; une réponse de ce chemin peut donc couvrir tous les éléments demandés.
- La couverture multilingue comprend seulement deux cas anglais.
- Aucun scénario ne contient de vrais montants, mais la fixture source B* correspondante contient des valeurs synthétiques en dehors de ce jeu.

Les cas B14 et B18 sont volontairement undetermined. B04 est partiel parce que la divergence est soutenue mais sa cause ne l’est pas. B05 est une contre-épreuve du verdict QA global : la question demande la donnée documentée et la lacune, et les deux sont annotées comme couvertes. Les nouveaux cas d’abstention autorisée utilisent uniquement des blockers explicites et périmétrés.

## 8. Utilisation future

Un futur test devra comparer un résultat QuestionCoverage candidat à ce jeu et rapporter séparément :

- précision et rappel de la décomposition;
- exactitude des liens de preuve et de blocker;
- faux positifs d’abstention autorisée;
- faux négatifs d’abstention autorisée;
- exactitude de partial_response_preferred et undetermined;
- fidélité à la portée, à la période et au type de source;
- conservation du statut épistémique.

La priorité de validation doit être zéro faux positif sur abstention_authorized. Les cas undetermined ne doivent pas être comptés comme réussites d’abstention : ils mesurent la capacité à refuser une décision que l’évidence ne justifie pas.

Cette phase ne modifie ni Financial QA, ni les contrats V1/V2, ni les prompts, ni l’intégration Ollama.
