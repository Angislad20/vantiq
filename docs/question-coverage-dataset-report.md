# VANTIQ Phase 5.4.10 — rapport du jeu de référence QuestionCoverage

Date : 2026-12-10  
Statut : VALIDATED_WITH_LIMITATIONS  
Périmètre : dataset et documentation synthétiques; aucune intégration de production.

## 1. Résumé

Le jeu de référence QuestionCoverage est créé pour établir un oracle indépendant avant l’implémentation d’un mécanisme de couverture. Il contient 20 scénarios, dont les six fixtures synthétiques existantes B04, B05, B10, B13, B14 et B18, et 14 cas supplémentaires couvrant les formes de questions demandées, deux langues et deux abstentions strictement justifiées.

Les annotations identifient 24 exigences. Les preuves attendues, candidates et bloquantes sont limitées à des IDs synthétiques définis dans l’inventaire du scénario. Aucun montant, valeur financière, extrait documentaire ou donnée d’entreprise réelle n’a été copié dans le JSON.

## 2. Fichiers créés

- tests/fixtures/question_coverage_reference.json — jeu structuré version 1.0.0.
- docs/question-coverage-reference-dataset.md — composition, règles d’annotation, couverture et limites.
- docs/question-coverage-dataset-report.md — présent rapport.

## 3. Répartition des scénarios

| Issue de référence | Nombre |
|---|---:|
| partial_response_preferred | 13 |
| abstention_authorized | 2 |
| undetermined | 5 |
| **Total** | **20** |

Les issues sont distinguées de response_coverage : 7 cas sont complets, 4 complets avec réserve, 2 partiels, 2 sans réponse sûre et 5 non évaluables. Le jeu comprend 17 décompositions complete, une ambiguous, une incomplete et une unsupported. Les questions sont en français pour 18 scénarios et en anglais pour 2.

Les deux cas abstention_authorized sont des fixtures synthétiques ajoutées avec des bloqueurs explicites, typés et limités au concept et à la période concernés. B14 et B18 n’ont pas été requalifiés : leurs marqueurs d’unité non confirmée ou de revue ne suffisent pas, à eux seuls, à produire une autorisation.

## 4. Contrôles effectués

- JSON chargé et analysé avec Python.
- 20 question_id uniques et 24 requirement_key uniques.
- Un inventaire de preuves présent pour chaque scénario.
- Toutes les références de preuve, candidates et bloqueuses existent dans l’inventaire de leur scénario.
- Les listes positives et négatives de chaque issue concordent avec les annotations.
- Les contraintes des abstentions autorisées sont respectées : décomposition complète, exigences obligatoires bloquées par des IDs typés, couverture none et aucun élément sûr à restituer.
- Les décompositions incomplete, ambiguous ou unsupported ont l’issue undetermined.
- Aucun champ de montant ou de valeur financière n’est inclus; les années et IDs ne représentent pas des montants.
- Tests existants ciblés : **53 réussis**.
- Comparaison SHA-256 : **41/41 fichiers Python/prompts** inchangés et **32/32 fichiers historiques data/raw/ et data/processed/** inchangés.

Commande de test exécutée :

    .venv/bin/python -m pytest -q financial_qa/tests/test_financial_qa.py financial_generation/tests/test_context_generation.py tests/test_abstention_contract_v2.py

Aucun lint n’a été lancé : aucun fichier Python n’a été créé ou modifié. Aucun benchmark ni appel Ollama n’a été exécuté.

## 5. Non-régression et contraintes

Aucun module de production, contrat V1/V2, prompt, pipeline Financial QA, validateur, calcul financier ou renderer n’a été modifié. FakeProvider et la configuration Ollama restent inchangés. Aucun appel réseau n’a été effectué.

Les contrôles de hachage comparent les fichiers présents avant la création du jeu à leur état après les tests. Ils confirment l’absence de changement aux fichiers Python/prompts couverts et aux fichiers historiques raw/processed présents dans les manifestes.

## 6. Limites restantes

- Le jeu est petit et synthétique; il ne mesure ni la fréquence réelle des formulations ni la performance d’un parseur général.
- Les annotations servent d’oracle test, mais leur revue humaine externe reste recommandée avant d’en faire un étalon d’acceptation définitif.
- Les deux abstentions positives testent des blockers construits explicitement pour le jeu; elles ne prouvent pas que les fixtures Financial QA actuelles savent produire de telles relations.
- B14 et B18 demeurent undetermined parce que leurs fixtures ne démontrent pas le lien typé nécessaire.
- Aucun code QuestionCoverage ni émetteur de PartialAbstentionAuthorization n’a été implémenté; aucune décision de production ne peut encore être tirée de ce dataset.

## 7. Verdict

Le dataset est valide comme base synthétique de tests et permet de mesurer séparément les liens prouvés, les réponses à privilégier, les abstentions strictement autorisées et les cas indéterminés. Le statut est **VALIDATED_WITH_LIMITATIONS** en raison de la taille et du caractère synthétique du jeu.

La Phase 5.4.10 s’arrête à la création des données de référence et de leur documentation. L’implémentation QuestionCoverage reste une étape ultérieure.
