# VANTIQ Phase 5.4.7 — conception du contrat d'abstention structurée

Date : 2026-12-10  
Statut : conception uniquement; aucun module, prompt, jeu de données ou comportement de production modifié.

## 1. Recommandation d'architecture

Il faut séparer deux décisions qui n'ont pas la même autorité :

1. **Proposition du fournisseur** : le modèle propose soit des claims, soit une abstention structurée. Il ne peut jamais proposer le résultat `rejected`.
2. **Résolution VANTIQ** : après contrôle des contrats et des preuves, le système produit l'un des quatre résultats `answer`, `partial`, `abstain` ou `rejected`.

Ainsi, `rejected` reste un résultat déterministe de validation et ne peut pas être choisi par le modèle. Une proposition de claims invalide ne sera jamais convertie en abstention. Seule une proposition d'abstention explicite, sans claim et avec une base autorisée peut aboutir à `abstain`.

Le renderer ne doit jamais utiliser le texte libre d'abstention du modèle. Le contrat proposé n'en contient pas : il transmet un code de raison et des références typées. VANTIQ compose ensuite un message FR/EN fixe et construit ses citations depuis les `EvidenceReference` déjà autorisées.

## 2. État actuel et contrats à préserver

`FinancialContext.answerability_status` est une décision amont et prend les valeurs `fully_answerable`, `partially_answerable` ou `not_answerable`. `GenerationDraft` contient `answer`, `claims`, les listes `uncertainties`/`contradictions`/`limitations` et un `abstention_reason` textuel.

Dans le flux actuel :

- `not_answerable` est traité avant l'appel fournisseur; l'orchestrateur crée un message déterministe et le renderer peut produire une abstention;
- `fully_answerable` et `partially_answerable` passent par le fournisseur;
- une draft vide peut satisfaire certaines vérifications structurelles si elle fournit un `answer` et un motif;
- `OutputValidator` ajoute néanmoins `NO_CLAIMS`, et `DeterministicRenderer` bloque alors le rendu;
- les réponses finales utilisent les claims, les tokens de valeur autorisés et les citations construites par le système. Le champ libre `answer` du fournisseur n'est pas le texte final.

Les prompts FR/EN version `2.0.0` décrivent `GenerationDraft` et l'abstention `not_answerable`, mais ne définissent pas une proposition d'abstention pour un contexte partiel. Le contrat actuel est `vantiq-financial-generation-1.0.0`. La nouvelle structure doit être versionnée sans modifier ce contrat en place.

## 3. Schéma minimal proposé

### 3.1 Proposition fournisseur — contrat v2

Le fournisseur renvoie une union discriminée à deux branches. `answer` et `partial` ne sont pas des choix de confiance laissés au modèle : VANTIQ les déduit du statut Financial QA et des contrôles exécutés.

```text
ClaimsProposalV2:
  contract_version: "vantiq-financial-generation-2.0.0"
  proposal_kind: "claims"
  response_language: "fr" | "en"
  claims: tuple[GeneratedClaim, ...]  # non vide; structure GeneratedClaim inchangée
  uncertainties: tuple[ID de missing_information_ids, ...]
  contradictions: tuple[ID de contradiction_ids, ...]
  limitations: tuple[ID de limitations admissibles, ...]
  abstention_basis: ()
```

Ou, pour une abstention proposée :

```json
{
  "contract_version": "vantiq-financial-generation-2.0.0",
  "proposal_kind": "abstain",
  "response_language": "fr",
  "claims": [],
  "uncertainties": [],
  "contradictions": [],
  "limitations": ["<ID de preuve de limitation déjà présent dans le contexte>"],
  "abstention_basis": [
    {
      "code": "evidence_not_confirmed",
      "reference_ids": ["<même ID autorisé dans le contexte>"]
    }
  ]
}
```

Les chaînes entre chevrons sont des placeholders explicatifs, pas des identifiants à utiliser. À l'exécution, chaque ID doit déjà figurer dans le contexte et dans la liste autorisée pour son champ.

La branche `claims` conserve les `GeneratedClaim` existants et leurs références financières contrôlées. `abstention_basis` est vide pour cette branche. La branche `abstain` exige zéro claim et au moins une base typée. Elle ne contient ni texte de réponse libre, ni montant, ni token de valeur. Les listes de lacunes, contradictions et limitations gardent leur rôle actuel; le validateur exige qu'elles préservent les éléments critiques du contexte.

### 3.2 Base d'abstention

Chaque base contient seulement :

- `code`, choisi dans une énumération fermée;
- `reference_ids`, non vide et lié à une seule famille d'allow-list.

Codes initiaux proposés :

| Code | Références permises | Condition déterministe minimale |
|---|---|---|
| `missing_information` | IDs de `FinancialContext.missing_information_ids` | Au moins une lacune existante. |
| `unresolved_contradiction` | IDs de `FinancialContext.contradiction_ids` | Au moins une contradiction existante et non résolue. |
| `evidence_not_confirmed` | IDs de limitation dont la preuve est non confirmée, conditionnelle, contradictoire ou porte une réservation | L'état épistémique ou la réservation doit être présent sur la preuve autorisée. |
| `evidence_requires_review` | IDs de limitation avec un statut explicite `needs_review` | Le statut de revue doit être porté par la preuve. Ne pas en déduire une cause OCR précise ou un score. |

Les références de valeur, de métrique et les IDs inventés ne sont jamais admis dans `abstention_basis`. `claim_id` n'y est pas utilisé. Une base qui cite une preuve dans la mauvaise famille est rejetée.

Pour B14, `evidence_not_confirmed` est suffisamment prudent avec les métadonnées disponibles; le renderer ne doit pas prétendre que l'unité précise est inconnue à moins qu'un champ typé ne le confirme. Pour B18, `evidence_requires_review` peut s'appuyer sur `verification_status=needs_review`, mais ne prouve pas à lui seul que l'OCR est la cause ni ne quantifie sa qualité.

### 3.3 Résultat final VANTIQ

La résolution produite après validation expose les quatre issues demandées :

```text
GenerationDecision.status = answer | partial | abstain | rejected
GenerationDecision.answerability_status = statut original de Financial QA
GenerationDecision.accepted_claims = claims qui ont passé les contrôles
GenerationDecision.abstention_basis = bases validées, ou vide
GenerationDecision.rejection_codes = codes internes non sensibles, ou vide
```

`answerability_status` n'est jamais remplacé par le résultat de génération. `rejected` est calculé par VANTIQ, jamais retourné par le fournisseur. Les erreurs de transport, de timeout, de contexte ou de fournisseur restent en plus dans les statuts opérationnels existants; elles ne sont pas maquillées en réponse financière.

## 4. Transitions Financial QA → génération → décision

| Statut Financial QA | Proposition fournisseur admise | Résultat final VANTIQ |
|---|---|---|
| `not_answerable` | Aucune. Le pipeline ne fait aucun appel fournisseur. | `abstain`, créé par VANTIQ à partir de l'answerability et des lacunes/contradictions disponibles. |
| `fully_answerable` | `claims`, avec au moins une claim. | `answer` si les claims requises sont validées; `partial` si seules certaines claims sont rendables et que le validator les accepte explicitement comme sous-ensemble; `rejected` si aucune claim n'est acceptée ou si un contrôle global échoue. Une proposition fournisseur `abstain` est rejetée dans le contrat initial, faute de base amont déterministe justifiant cette abstention sur un contexte complet. |
| `partially_answerable` | `claims` ou `abstain`. | `partial` s'il reste au moins une claim validée; `abstain` si la proposition d'abstention vide satisfait toutes les règles de base; `rejected` pour une transition non autorisée ou une proposition invalide. |

Cette table interdit toute promotion d'un contexte partiel en réponse complète. Si le modèle renvoie `proposal_kind=claims` avec des claims qui échouent toutes aux contrôles, le résultat est `rejected`; le système ne jette pas ces claims pour transformer le draft en abstention réussie. Si certaines claims sont acceptées et d'autres rejetées, le résultat peut devenir `partial` seulement si le comportement existant d'acceptation par claim ne détecte aucune erreur globale et préserve les lacunes/contradictions.

### Conditions d'une abstention sur un contexte partiel

Une proposition `abstain` n'est admissible que si :

1. le contexte original vaut `partially_answerable`;
2. `claims` est vide — aucune claim n'est supprimée, ignorée ou convertie;
3. au moins une base d'abstention est fournie;
4. chaque ID est exact, existe dans le FinancialContext et correspond à l'allow-list du code choisi;
5. les lacunes et contradictions critiques du contexte restent intégralement visibles dans les références de la proposition;
6. le draft ne contient aucune valeur financière, citation libre ou explication textuelle de modèle dans la branche abstention;
7. la langue de réponse est égale à celle demandée par le contexte.

Le validateur peut confirmer qu'une base est réelle et autorisée, mais ne peut pas prouver par IDs seuls qu'aucune claim utile ne serait possible ou que la base est pertinente à toutes les sous-parties de la question. L'abstention partielle doit donc être une décision conservatrice, traçable et signalée pour revue si sa pertinence ne peut être déterminée par les champs Financial QA. Une future issue déterministe `abstention_eligibility` issue de Financial QA améliorerait cette garantie; elle n'est pas présumée présente aujourd'hui.

Une abstention provider sur `fully_answerable` n'est pas admise initialement. Si des cas légitimes existent où un tel contexte ne permet finalement aucune réponse sûre, il faut d'abord représenter ce blocage de façon déterministe dans Financial QA plutôt que d'autoriser une raison libre du modèle.

## 5. Règles de validation

### Contrat et transitions

- Vérifier le `contract_version` et la forme exacte de l'union discriminée.
- `proposal_kind=claims` exige une ou plusieurs claims et une base d'abstention vide.
- `proposal_kind=abstain` exige zéro claim, au moins une base et aucun texte libre.
- La langue est celle du contexte, jamais une décision du fournisseur.
- `rejected` n'existe pas dans le JSON fournisseur. VANTIQ l'émet après échec de schéma, transition, autorisation ou validation.
- Aucune génération ne part pour `not_answerable`, contexte non exploitable ou budget bloqué.

### Claims

Réutiliser les validators existants sans diminuer leurs contrôles : Evidence ID, type de source, provenance, tokens financiers, unité, devise, signe, période, statut épistémique, citations libres, lacunes et contradictions. Les contrôles mécaniques ne prouvent toujours pas la fidélité sémantique; la revue humaine reste nécessaire.

### Bases d'abstention

- Vérifier le code fermé puis le sous-ensemble exact de références correspondant à ce code.
- Interdire les doublons, IDs mal formés, IDs inconnus, valeurs/métriques à la place de preuves et champs texte libres.
- Exiger que les lacunes et contradictions obligatoires soient toutes représentées; ne pas convertir une lacune en valeur nulle.
- Pour `evidence_not_confirmed`, contrôler les propriétés réelles de la preuve, pas le texte de la claim.
- Pour `evidence_requires_review`, ne s'appuyer que sur un statut de revue explicite disponible. Ne pas inventer une confiance OCR numérique, ni interpréter l'absence de score comme un score faible.
- Les IDs éventuellement contenus dans une base ne sont pas une preuve de pertinence sémantique. Le résultat doit conserver `human_review_required` lorsque cette pertinence n'est pas déterminable.

## 6. Comportement du renderer

| Résultat | Rendu déterministe |
|---|---|
| `answer` | Rendre les claims validées, remplacer les tokens uniquement par les références financières autorisées et construire les citations depuis le contexte. Conserver les réserves et la revue sémantique. |
| `partial` | Rendre seulement les claims acceptées; ajouter les notes déterministes sur toutes les lacunes, contradictions, réserves et claims rejetées pertinentes. Ne jamais masquer une omission pour paraître complet. |
| `abstain` | Ignorer tout texte de réponse du fournisseur. Sélectionner un modèle de phrase FR/EN à partir du code validé, puis citer uniquement les preuves/lacunes/contradictions autorisées. Aucun montant ni claim financière. Pour `not_answerable`, le texte vient du chemin système existant. |
| `rejected` | Ne rendre aucune claim, valeur ou citation financière. Retourner un statut de rejet et des codes internes sûrs. L'interface peut afficher un message technique localisé générique; elle ne doit pas reprendre le texte du fournisseur. Ne pas présenter cela comme une abstention justifiée. |

Dans le résultat final, le champ `answer` provient du renderer et non du modèle. Le texte des claims reste le contenu proposé par le modèle après validation structurelle; la validation sémantique n'est pas garantie par ce contrat.

## 7. Exemples synthétiques pour B10, B13, B14 et B18

Les IDs et tokens dans cette section sont des placeholders de schéma, pas des références à utiliser. Aucun montant ou texte de génération Ollama n'est reproduit.

### B10 — valeur publiée confirmée

Contexte `fully_answerable`, sans lacune ni limitation admissible. Le modèle doit proposer `claims`. Une abstention sans base vérifiable est `rejected`; un ID de preuve ajouté à `uncertainties` reste non autorisé.

```text
proposal_kind = claims
claim_type = published_fact
evidence_ids = [ID déjà autorisé dans evidence_ids]
value_reference_ids = [value_ref déjà autorisé et rattaché à cette preuve]
```

### B13 — valeur conditionnelle

Contexte partiel, preuve et référence de valeur conditionnelles. Une claim `limitation`/`hypothesis` avec le token exact peut donner un résultat `partial` si le but est de décrire la donnée conditionnelle. Si la question exige une valeur confirmée et qu'aucune claim sûre ne peut répondre à cette demande, une proposition `abstain` avec `evidence_not_confirmed` et l'ID de limitation autorisé peut donner `abstain`. La claim ne peut pas être un fait publié confirmé.

### B14 — unité non confirmée, aucune valeur autorisée

Contexte partiel; la référence financière est absente. Le choix conservateur pour une question demandant un montant est `abstain` avec `evidence_not_confirmed`, référencé par l'ID de preuve admis comme limitation. Aucun token financier ne peut apparaître. Le message système doit rester générique tant qu'une raison d'unité n'est pas portée par un champ typé du contexte.

### B18 — preuve à revoir

Contexte partiel, preuve `needs_review` et valeur conditionnelle. Si la preuve est le seul support de la réponse demandée, `abstain` avec `evidence_requires_review` est admissible; le renderer ne dit pas « OCR faible » et ne cite aucun score. Si d'autres preuves confirmées répondent à une partie, `partial` peut rendre ces seules claims et signaler la revue requise.

## 8. Compatibilité et stratégie de migration

Le changement est une rupture de schéma : `GenerationDraft` v1 ne porte pas de branche d'abstention machine-lisible. Recommandation de versionnement : garder `vantiq-financial-generation-1.0.0` et les prompts FR/EN actuels immuables; créer un nouveau modèle de proposition et un nouveau contrat (`vantiq-financial-generation-2.0.0`), avec prompts FR/EN versionnés séparément (par exemple `3.0.0`) qui déclarent explicitement le contrat 2.

Migration proposée :

1. **Adaptateur de lecture v1** : pour les drafts v1 qui ont des claims et passent les validations, déduire le résultat système `answer`/`partial` depuis Financial QA. Un draft v1 vide reste rejeté, même s'il a `abstention_reason`; ne pas le requalifier automatiquement en abstention.
2. **V2 explicite** : seul le parser v2 accepte `proposal_kind=abstain` et `abstention_basis`. Il contrôle le code et les références avant le renderer.
3. **Provider et prompts** : mettre à jour FakeProvider, parser Ollama et prompts FR/EN de manière coordonnée. Le provider par défaut reste FakeProvider; aucune activation de B3 n'est impliquée.
4. **Consommateurs** : exposer le nouveau `GenerationDecision.status` sans supprimer les statuts opérationnels existants (`provider_error`, `invalid_response`, `context_budget_exceeded`, etc.). Au besoin, maintenir temporairement `FinalFinancialAnswer.status=blocked` pour les clients v1 derrière un adaptateur explicite, sans confondre le statut interne `rejected` avec `abstain`.
5. **Dépréciation** : retirer `GenerationDraft.answer` et `abstention_reason` du contrat provider v2 après migration. Ces champs peuvent être lus par l'adaptateur v1, mais le renderer ne doit jamais les utiliser comme texte final.

## 9. Risques de régression

- Un `abstain` trop facile à obtenir peut réduire le taux de réponses utiles; un code de raison et une preuve valide ne démontrent pas à eux seuls que toute la question était sans réponse.
- Autoriser l'abstention sur `fully_answerable` sur la seule déclaration du modèle ferait dépendre la décision d'un texte subjectif; c'est exclu dans la première version.
- Convertir un draft avec claims rejetées en abstention ferait disparaître une erreur de génération; le résultat doit rester `rejected` si aucune claim n'est acceptée.
- Un texte libre de motif pourrait introduire de nouvelles affirmations, des montants ou des références; le design le supprime.
- Le statut `needs_review` n'est pas une mesure OCR. Un texte de rendu trop spécifique pourrait inventer la cause ou la gravité de la revue.
- Les claims peuvent passer les validations mécaniques sans être sémantiquement soutenues; l'interface doit maintenir la revue humaine.
- Un changement de schéma Qwen/Ollama peut accroître les erreurs de parsing; le modèle doit être réévalué avec les mêmes contextes synthétiques après migration.
- Le résultat `partial` dépend de la définition de couverture. Sans liste déterministe des parties demandées et servies, les métriques de complétude doivent être présentées comme limitées.

## 10. Tests nécessaires avant implémentation

### Contrat et transitions

- Tests JSON/schema pour les deux branches, tous champs requis, code inconnu, base vide, claims dans branche abstention et abstention_basis dans branche claims.
- Matrice de transitions pour `fully_answerable`, `partially_answerable` et `not_answerable`.
- Vérifier qu'une requête `not_answerable` n'appelle aucun provider et produit l'abstention système.
- Vérifier qu'une proposition v2 `answer` ne peut pas promouvoir un contexte partiel.
- Vérifier qu'un draft de claims malformé ou entièrement rejeté aboutit à `rejected`, jamais à `abstain`.

### Allow-lists et raisons

- Une base `missing_information` n'accepte que des IDs de `missing_information_ids`.
- Une base `unresolved_contradiction` n'accepte que des `contradiction_ids`.
- `evidence_not_confirmed` exige une limitation réelle non confirmée/réservée.
- `evidence_requires_review` exige un statut explicite de revue; l'absence de score n'en crée pas un.
- Tester ID inconnu, ID correct dans la mauvaise famille, doublon et omission d'une lacune/contradiction obligatoire.
- Aucun token de valeur, montant littéral, citation libre ou texte de motif ne passe dans la branche abstention.

### Render et migration

- Rendu FR et EN par modèles système fixes, citations déterministes et aucune utilisation du texte libre du modèle.
- B10 answer; B13 partial et abstention conditionnelle; B14 abstention sans valeur; B18 revue requise sans prétendre mesurer l'OCR.
- `rejected` rend zéro claim et zéro citation, avec diagnostic non sensible.
- V1 avec claims compatibles continue de fonctionner; V1 vide avec `abstention_reason` reste rejeté.
- FakeProvider garde le même comportement par défaut; aucune API ou réseau requis.
- Non-régression de Financial QA, du budget, des validateurs de valeurs/preuves, des citations et du renderer.
- Revue humaine sur les exemples synthétiques avant un pilote Ollama; résultats rapportés séparément pour conformité de contrat et qualité sémantique.

Aucun test n'a été exécuté pendant cette phase de conception; la suite ci-dessus est une condition de validation de l'implémentation.

## 11. Recommandation finale

Retenir le contrat à deux étages : **une proposition fournisseur `claims` ou `abstain`, puis une décision VANTIQ typée `answer`, `partial`, `abstain` ou `rejected`**. C'est le changement minimal qui rend l'abstention explicite tout en gardant le rejet hors du contrôle du modèle. Utiliser des codes fermés et des références qui appartiennent aux allow-lists actuelles; ne transmettre aucun texte de motif à afficher.

Avant intégration, il faut figer le lien code→allow-list, décider comment Financial QA expose l'éligibilité d'une abstention partielle pertinente à la question, confirmer les messages FR/EN du renderer, et réussir les tests de transition et de non-régression. Pour B14 et B18, les messages doivent rester génériques tant que le contexte ne porte pas une cause typée; aucun montant, score OCR ou référence ne doit être supposé. Le diagnostic B10/B13/B14/B18 doit ensuite être rejoué avec FakeProvider puis, séparément, avec le modèle local. B3 reste expérimental et désactivé par défaut.
