# VANTIQ Phase 5.4.8 — rapport d'implémentation du contrat d'abstention V2

Date : 2026-12-10  
Statut : `VALIDATED_WITH_LIMITATIONS`  
Périmètre : contrats V2, validation des autorisations et résolution déterministe; aucun branchement Ollama.

## Résumé

Le contrat V2 est ajouté sans modifier la définition des contrats V1. Il distingue une proposition fournisseur `claims` ou `abstain` d'une décision finale créée par VANTIQ : `answer`, `partial`, `abstain` ou `rejected`.

Le contrôle demandé est appliqué : un contexte `partially_answerable` ne suffit pas à autoriser une abstention. Le résolveur exige un objet explicite `PartialAbstentionAuthorization`, lié au même `request_id` et contenant exactement les mêmes bases que la proposition. Ces bases sont ensuite validées contre les allow-lists du contexte. Aucun émetteur de cette autorisation n'existe encore dans Financial QA; en l'absence de cet objet, la proposition aboutit à `rejected`.

Les claims V2 réutilisent le validateur structurel et l'`OutputValidator` existants via un adaptateur V1 en mémoire. Toutes les claims rejetées donnent `rejected`; un sous-ensemble accepté donne `partial`. Une erreur technique aboutit à un résultat rejeté, jamais à une abstention réussie.

## Fichiers créés et modifiés

| Fichier | Changement |
|---|---|
| `financial_generation/contracts_v2.py` | Nouveaux modèles immuables pour `ClaimsProposalV2`, `AbstentionProposalV2`, `AbstentionBasis`, autorisation partielle et `GenerationDecision`. |
| `financial_generation/abstention_v2.py` | Validation structurelle et des allow-lists, résolution de proposition, abstention système `not_answerable` et résultat de rejet pour erreurs techniques. |
| `financial_generation/__init__.py` | Exports publics additifs pour les modèles et fonctions V2. |
| `tests/test_abstention_contract_v2.py` | Tests hors ligne sur les branches V2, les transitions, les allow-lists, les fixtures synthétiques et la compatibilité V1. |
| `docs/structured-abstention-v2-implementation.md` | Rapport de cette phase. |

`financial_generation/contracts.py`, `GenerationDraft`, les validateurs V1, les prompts, le pipeline de production et les données historiques n'ont pas été modifiés. Aucun dépendance n'a été ajoutée.

## Contrats V2 ajoutés

### Propositions fournisseur

- `ClaimsProposalV2` exige au moins une `GeneratedClaim`, des listes de références typées et une base d'abstention vide.
- `AbstentionProposalV2` exige zéro claim et au moins une base d'abstention typée. Le modèle ne peut fournir ni réponse libre ni motif textuel à afficher.
- `AbstentionBasis` accepte uniquement les codes fermés `missing_information`, `unresolved_contradiction`, `evidence_not_confirmed` et `evidence_requires_review`.
- Les deux propositions portent le contrat `vantiq-financial-generation-2.0.0` et la langue demandée.

Le fournisseur ne peut pas proposer `rejected`. Ce statut appartient exclusivement à VANTIQ.

### Décision VANTIQ

`GenerationDecision` porte le statut final, le statut d'answerability amont, la langue, les claims acceptées, la base d'abstention ou les codes de rejet. Ses invariants empêchent notamment :

- `answer` sans contexte complet et claim acceptée;
- `partial` sans claim acceptée;
- une abstention partielle sans base;
- une réponse `rejected` contenant des claims rendables ou sans code de rejet.

`answerability_status` reste distinct du statut final et n'est jamais remplacé par celui-ci.

## Règles de validation implémentées

Pour les propositions `claims`, le résolveur adapte en mémoire les claims au contrat V1, puis appelle `validate_generation_draft` et `OutputValidator`. Il ne reçoit aucun champ de réponse libre du fournisseur. Les preuves, tokens, périodes, unités, devises, statuts épistémiques, lacunes et contradictions restent soumis aux contrôles existants.

Pour les propositions `abstain`, les références sont contrôlées par famille :

| Code | Allow-list contrôlée |
|---|---|
| `missing_information` | `FinancialContext.missing_information_ids` et le champ `uncertainties`. |
| `unresolved_contradiction` | `FinancialContext.contradiction_ids` et le champ `contradictions`. |
| `evidence_not_confirmed` | preuves présentes dans l'allow-list de limitations actuelle, avec statut non confirmé ou réservation. |
| `evidence_requires_review` | mêmes preuves admissibles en limitation, avec `verification_status == "needs_review"`. |

Les références de limitation restent un sous-ensemble des preuves existantes et doivent aussi satisfaire le prédicat de limitation déjà appliqué par `OutputValidator`. Aucune allow-list n'est élargie. Une référence dans la mauvaise famille, inconnue, non pertinente au code ou manquante face à une lacune/contradiction obligatoire est rejetée.

## Résolution déterministe

- **`fully_answerable` + claims** : `answer` si toutes les claims sont acceptées; `partial` si certaines sont acceptées et d'autres rejetées; `rejected` si aucune claim ne reste rendable.
- **`partially_answerable` + claims** : `partial` si au moins une claim est acceptée; `rejected` si aucune ne l'est.
- **`partially_answerable` + abstention** : `abstain` seulement si les références et les codes sont valides et si une autorisation explicite liée à la requête correspond exactement à la base de la proposition. Sans autorisation, `rejected`.
- **`fully_answerable` + abstention fournisseur** : `rejected` dans cette version.
- **`not_answerable`** : `resolve_not_answerable_context` crée l'abstention système déterministe. Le résolveur ne demande aucun fournisseur; une proposition fournisseur pour ce contexte est rejetée.
- **Erreur technique** : `resolve_provider_failure` produit `rejected` avec un code fermé (`provider_error`, `provider_timeout`, `provider_unavailable`, `context_not_usable` ou `context_budget_exceeded`). Une erreur technique ne passe jamais dans la branche `abstain`.

Une proposition de claims dont toutes les claims sont rejetées ne peut pas être convertie en abstention, même si le contexte est partiel.

## Résultats des tests et contrôles

- Tests V2 ciblés : **24 réussis**.
- Suite active hors `archive/` : **230 réussis, 1 ignoré**.
- Ruff sur les fichiers Python modifiés : **réussi**.
- Compilation Python des nouveaux contrats, du résolveur et du fichier de test : **réussie**.

Les tests couvrent les deux branches, la construction structurelle, les trois statuts Financial QA, les références des quatre familles, les IDs inconnus ou mal placés, les autorisations absentes ou liées à une autre requête, les claims toutes rejetées ou partiellement acceptées, les erreurs techniques, l'abstention `not_answerable` et l'usage du contrat V1 inchangé.

Les fixtures B10, B13, B14 et B18 sont synthétiques et ont été utilisées hors ligne. B04 (contradiction) et B05 (lacune partielle) vérifient aussi les deux familles de références correspondantes. Aucun appel Ollama, prompt Ollama, accès réseau ou donnée FILTISAC n'a été utilisé.

## Compatibilité et limites restantes

- Le contrat et les validateurs V1 restent inchangés. L'export public `financial_generation` ajoute les symboles V2.
- Aucun parseur JSON/provider n'a été basculé vers V2; les prompts FR/EN restent en version actuelle. FakeProvider et son statut par défaut restent inchangés.
- Le résolveur n'est pas encore intégré à `FinancialGenerationPipeline` ni au renderer. Cette phase fournit les contrats et la décision déterministe, pas le texte final localisé.
- `PartialAbstentionAuthorization` est un objet explicite fourni par l'appelant de confiance. Aucun composant Financial QA n'émet encore cette autorisation et aucun critère déterministe de pertinence question→preuve n'a été inventé. L'intégration devra fournir cet émetteur ou conserver le refus par défaut.
- La validation d'IDs ne démontre pas qu'une raison est sémantiquement pertinente à toute la question. Une revue humaine peut rester requise.
- Les statuts opérationnels existants du pipeline ne sont pas remplacés; la nouvelle `GenerationDecision` n'est pas encore projetée dans `FinalFinancialAnswer`.

## Verdict et prochaine étape

Le contrat, les contrôles d'autorisation et le résolveur V2 sont implémentés et testés. La validation est limitée à ces composants; le flux applicatif V1 continue de fonctionner sans les appeler. Le statut est donc **`VALIDATED_WITH_LIMITATIONS`**.

Avant l'intégration du provider ou du renderer, il faudra définir qui émet l'autorisation d'abstention partielle et comment Financial QA relie une limitation aux éléments précis de la question. Ensuite seulement, mettre à jour le parseur et les prompts FR/EN dans une étape distincte, en conservant FakeProvider par défaut et en réévaluant B10/B13/B14/B18 hors ligne avant tout test Ollama.
