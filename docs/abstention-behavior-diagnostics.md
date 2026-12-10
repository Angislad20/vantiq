# VANTIQ Phase 5.4.6 — diagnostic des abstentions et des cas difficiles

Date : 2026-12-10  
Périmètre : audit du contrat, des prompts, des validateurs et du renderer; tests hors ligne sur les fixtures synthétiques B10, B13, B14 et B18.  
Statut : diagnostic terminé; aucune modification de production; variante B3 non activée.

## Résumé

Le contrat distingue le verdict documentaire de Financial QA (`fully_answerable`, `partially_answerable`, `not_answerable`), mais il ne représente pas complètement le résultat de génération. Une abstention déterministe existe pour `not_answerable`. En revanche, une requête classée répondable ou partiellement répondable ne dispose pas d'une issue de génération `abstain` exploitable de bout en bout : un draft vide peut passer le validateur structurel avec un motif, mais `OutputValidator` le bloque systématiquement avec `NO_CLAIMS`, puis le renderer ne produit aucun texte.

Les contrôles Python observés sont conservateurs et cohérents avec les allow-lists. Les rejets B3 proviennent principalement d'identifiants d'incertitude placés dans un champ où aucun ID n'est autorisé; les rejets B13 et B18 incluent aussi le refus métier d'affirmer comme faits des valeurs conditionnelles ou à revoir. Le cas B14 révèle une limite différente : le contexte protège correctement l'absence de montant autorisé, mais le modèle doit formuler une limitation sans valeur; il ne peut pas demander une abstention justifiée rendue par le système.

Les quatre chemins ont été exercés avec les fixtures synthétiques. Une claim adaptée à chaque preuve — fait publié pour B10, limitation pour B13, B14 et B18 — peut être validée mécaniquement puis rendue. Cela démontre une possibilité structurelle, pas la fidélité sémantique d'un modèle.

## Sources examinées

- Rapports Phase 5.4.3, 5.4.4 et 5.4.5, dont les résultats B3 déjà exécutés.
- Contrats `FinancialContext`, `GeneratedClaim` et `GenerationDraft`.
- Prompts versionnés FR/EN v2.0.0.
- `validate_generation_draft`, `OutputValidator`, `EvidenceValidator` et `FinancialValueValidator`.
- `GenerationOrchestrator`, `FinancialGenerationPipeline` et `DeterministicRenderer`.
- Scénarios synthétiques versionnés de Phase 5.2, reconstruits en mémoire via les mêmes helpers que le benchmark.

Aucun appel Ollama n'a été fait pendant cet audit. Aucun prompt complet, texte brut généré ou montant n'a été écrit dans les livrables.

## État des quatre contextes

| Scénario | Answerability du contexte | État des preuves | Valeur autorisée | Lacune `missing_information` | Signal de limitation et résultat B3 rapporté |
|---|---|---|---:|---:|---|
| `B10-POSITIVE-XOF` | `fully_answerable` | preuve publiée confirmée | oui | 0 | B3 a placé un ID inconnu dans `uncertainties`; le validateur a rejeté cette référence. |
| `B13-CONDITIONAL` | `partially_answerable` | preuve et valeur conditionnelles | oui | 0 | B3 a placé un ID autorisé dans un autre espace dans `uncertainties`; le contrôle métier a aussi refusé la présentation de cette valeur comme fait publié confirmé. |
| `B14-UNIT-UNCERTAIN` | `partially_answerable` | preuve non confirmée; `unit_label` signale une unité non confirmée | non | 0 | B3 n'a produit aucune claim rendable et a ajouté une référence non autorisée dans `uncertainties`; le contrôle `NO_CLAIMS` a bloqué le draft. |
| `B18-LOW-OCR` | `partially_answerable` | preuve conditionnelle, `verification_status=needs_review`, réserve présente | oui, mais conditionnelle | 0 | B3 a placé une référence de preuve dans `uncertainties`; les contrôles métier ont refusé sa présentation comme fait confirmé. |

Selon le rapport Phase 5.4.5, B3 a été accepté dans 18/26 essais au total (9/13 dans chaque répétition); chacun des quatre scénarios ciblés est resté rejeté aux deux répétitions. Pour B10, le rapport compte un ID inconnu dans `uncertainties`, mais son code de validation normalisé mentionne `value_reference_ids` alors que le compteur de références de valeur manquantes vaut zéro. C'est une incohérence de diagnostic du rapport antérieur; le draft brut n'ayant pas été conservé, l'exception exacte qui a déclenché le rejet B10 ne peut pas être reconstituée. Le test hors ligne vérifie séparément que tout ID de preuve placé dans `uncertainties` est bien rejeté par les règles Python actuelles.

Les quatre contextes construits dans les tests ont une liste `missing_information_ids` vide et aucune contradiction. Il est donc correct que `uncertainties` reste vide dans ces cas. Pour B13, B14 et B18, l'ID de la preuve peut en revanche servir à désigner une limitation, sous les règles actuelles. Les listes d'incertitudes et de limitations ne sont pas interchangeables.

## Le contrat distingue-t-il les quatre issues ?

| Issue recherchée | État actuel |
|---|---|
| Réponse analysable | Oui, indirectement : `fully_answerable` et au moins une claim autorisée. |
| Réponse partielle | Oui, indirectement : `partially_answerable`, avec claims soutenues et réserves/lacunes conservées. |
| Abstention justifiée | Oui uniquement pour `not_answerable`, qui est traité de façon déterministe sans fournisseur. Le champ `abstention_reason` existe, mais n'ouvre pas une voie de rendu pour un contexte répondable ou partiel. |
| Aucune claim rendable | Représentable comme tuple vide dans `GenerationDraft`, mais non rendable : `OutputValidator` émet `NO_CLAIMS`, puis le renderer bloque et retourne un texte vide. Ce cas reste distinct d'une abstention affichable. |

Le contrat possède un champ textuel `abstention_reason`, mais pas de disposition explicite du draft comme `answer`/`partial`/`abstain`. Le validateur structurel accepte un draft vide si ce motif et un `answer` non vide sont fournis; `OutputValidator` le bloque quand même sans claim. Le renderer n'utilise pas `abstention_reason` pour construire un message d'abstention. Le pipeline n'a donc pas d'issue « abstention décidée par le générateur sur contexte partiel ».

Cette différence est importante : `not_answerable` est un verdict du système sur les preuves disponibles; l'absence de claim est un résultat de génération; `output_rejected` est un échec de validation. Les fusionner automatiquement risquerait de masquer un draft défectueux.

## Causes des résultats observés

### Instructions et comportement du modèle

Les prompts FR et EN limitent déjà `uncertainties` aux IDs de `missing_information_ids` et demandent de ne pas inventer d'ID. La variante B3 rend explicitement les allow-lists vides et renforce cette règle, mais les essais rapportés comportent encore des IDs inconnus ou utilisés dans le mauvais champ. Pour les essais concernés, c'est un défaut de conformité du modèle à l'instruction, pas une raison d'élargir les allow-lists.

Les prompts disent de ne jamais présenter une donnée conditionnelle, non vérifiée ou à revoir après OCR comme confirmée. Ils énumèrent aussi `limitation` et `hypothesis`, mais ne donnent pas une règle de décision précise indiquant quel type de claim choisir pour chaque état épistémique, et quoi faire lorsqu'aucune assertion financière ne peut être rendue. Cela laisse une marge de génération que les validateurs ferment ensuite.

### Information portée par le FinancialContext

- **B10 :** contexte suffisant pour une valeur publiée confirmée; aucune incertitude ni réserve n'est présente. Une liste d'incertitudes non vide n'est pas soutenue par les données du contexte.
- **B13 :** l'état `conditional` est porté par la preuve et la référence de valeur, dont le `condition_status` est également conditionnel. Le contexte n'inclut pas de lacune `missing_information`; une claim de limitation ou d'hypothèse est possible sans la présenter comme un fait confirmé.
- **B14 :** la preuve est `unconfirmed`, son unité est signalée « non confirmée » et aucune référence financière n'est autorisée. C'est suffisant pour interdire un montant, mais le contexte n'a ni lacune formelle, ni motif d'abstention, ni réservation expliquant de façon typée la cause de l'incertitude d'unité. L'explication repose sur les métadonnées de la preuve.
- **B18 :** le contexte porte `needs_review` et une réservation; une référence de valeur existe, mais son statut reste conditionnel. Dans la preuve structurée construite, `extraction_method` est vide et `extraction_confidence` absente. Le contexte signale donc qu'une revue est nécessaire, sans fournir de mesure d'OCR qui permettrait d'en caractériser la qualité ou la gravité.

### Contrat de sortie

Le contrat sait représenter des claims `limitation` ou `hypothesis` liées à une preuve et des valeurs non confirmées. Il ne définit toutefois pas un statut de claim « aucune assertion financière autorisée », ni un état distinct d'abstention pour un contexte partiellement répondable. B14 est le cas le plus net : le contexte retire le jeton de valeur, mais ne propose pas un chemin de sortie d'abstention partielle.

### Décisions des validateurs Python

Les rejets sont conformes aux règles actuelles :

- une référence dans `uncertainties` doit appartenir à `missing_information_ids`; une preuve simplement autorisée comme evidence ou limitation ne suffit pas ;
- une preuve/valeur non confirmée ne peut pas soutenir `published_fact` ou `calculated_metric` confirmée ;
- `OutputValidator` rejette un draft sans claims avec `NO_CLAIMS` ;
- le renderer ne restitue aucune réponse lorsque toutes les claims sont absentes ou rejetées.

Ces contrôles ont correctement empêché l'affichage d'affirmations financières non soutenues. Les assouplir ou déplacer automatiquement un ID d'un champ à l'autre ne corrigerait pas la cause et réduirait la garantie d'autorisation.

## Tests hors ligne ajoutés et résultats

Nouveau fichier : `tests/test_abstention_behavior.py`.

Les 19 cas paramétrés vérifient :

- la construction des quatre contextes et leurs statuts d'answerability;
- l'absence de lacunes/contradictions autorisant des IDs dans les champs correspondants;
- la validation et le rendu d'une claim synthétique prudente pour chaque scénario;
- le rejet d'un ID de preuve placé dans `uncertainties` sans lacune correspondante;
- le rejet d'une claim `published_fact` appuyée par une preuve conditionnelle ou non confirmée;
- le blocage d'un draft vide avec `abstention_reason`, malgré son acceptation par le validateur structurel.

Résultats réellement exécutés :

- `.venv/bin/python -m pytest --ignore=archive -q` : **206 réussis, 1 ignoré**, suite active hors `archive/`.
- `.venv/bin/python -m ruff check tests/test_abstention_behavior.py` : **réussi**.
- Tests ciblés : les 19 cas du nouveau fichier sont inclus dans la suite globale et passent.

Les tests utilisent les fixtures synthétiques existantes, construisent les contextes en mémoire et n'appellent aucun provider. Ils vérifient des contrats mécaniques et le rendu, pas la pertinence sémantique d'une phrase générée.

## Améliorations minimales proposées — non intégrées

1. **Préciser la règle dans les prompts FR/EN.** Si une valeur est conditionnelle, non confirmée ou à revoir, ne pas produire `published_fact`/`calculated_metric`; utiliser `limitation` ou `hypothesis` uniquement si le contexte apporte un support explicite. Pour une unité non confirmée ou une preuve OCR à revoir, ne pas produire de valeur. Si aucune claim soutenue n'est possible, exprimer une abstention structurée, sans fabriquer d'ID.
2. **Séparer les issues de génération.** Ajouter lors d'une phase ultérieure une disposition typée pour distinguer une réponse avec claims, une réponse partielle et une abstention explicite. Le renderer devrait créer le texte d'abstention à partir d'un motif contrôlé et des seules références autorisées, sans réutiliser le texte libre du modèle comme réponse.
3. **Garder l'échec de validation distinct de l'abstention.** Une claim rejetée ou un draft malformé ne devrait pas devenir automatiquement une abstention considérée valide. Conserver un statut bloqué/rejeté pour ces erreurs, même si un chemin d'abstention volontaire est ajouté.
4. **Enrichir la provenance OCR uniquement à partir de données existantes.** Propager `extraction_method`, `extraction_confidence` et, si le modèle source les fournit, un indicateur explicite de revue OCR. Ne pas inventer de score pour B18 ni inférer un niveau de confiance numérique depuis `needs_review`.
5. **Documenter la politique de claim par statut épistémique.** Définir et tester les combinaisons permises entre `claim_type`, `epistemic_status`, présence d'un jeton financier et revue humaine, tout en gardant les allow-lists inchangées.

Aucune de ces propositions n'a été ajoutée aux modules de production ou aux prompts versionnés.

## Tests à prévoir avant toute intégration

- Tests de contrat FR/EN pour les sorties `answer`, `partial` et `abstain`, y compris abstention sans claim et réponse partielle sans montant.
- Tests de rendu déterministe de l'abstention, de son statut et de ses citations; absence de claims affirmatives dans cette voie.
- Tests montrant qu'un draft invalide, une valeur non autorisée ou une citation fabriquée reste bloqué et ne peut pas être converti en abstention « réussie ».
- Cas B10 à B18 répétés avec FakeProvider, puis réévalués sur le modèle local seulement après validation du contrat, sur fixtures synthétiques.
- Tests de conservation du statut conditionnel, de l'unité non confirmée, des réserves OCR et de l'absence de `extraction_confidence`.
- Revue humaine de la fidélité sémantique : les tests automatiques présents ne prouvent pas qu'une limitation formulée par un modèle est fidèle à sa preuve.

## Risques de régression

- Autoriser des drafts vides sans disposition explicite pourrait faire passer une réponse malformée pour une abstention valide.
- Utiliser le champ libre `abstention_reason` comme texte final pourrait permettre des affirmations non étayées ou des références inventées.
- Une règle trop stricte choisissant toujours `limitation` peut surqualifier des observations pourtant exploitables; une règle trop permissive peut transformer une donnée conditionnelle en fait.
- L'ajout de métadonnées OCR change le contexte sérialisé, les prompts et potentiellement le budget; il faut protéger la compatibilité et la provenance.
- Le passage d'une preuve non confirmée à une claim `hypothesis` nécessite toujours une revue humaine; le label ne démontre pas à lui seul que l'hypothèse est sémantiquement valable.

## Conclusion

Les erreurs observées ne justifient ni l'élargissement des allow-lists ni l'assouplissement des validateurs. Pour B10, le contexte n'autorise aucune incertitude; pour B13 et B18, les contrôles Python refusent correctement la présentation de données non confirmées comme faits publiés. Pour B14, le contexte interdit correctement le montant, mais le contrat ne possède pas d'issue d'abstention partielle rendable. Des claims adaptées aux preuves de chaque fixture peuvent être rendues sous revue sémantique humaine; le benchmark B3 montre que le modèle n'a pas produit ces formes de façon fiable dans les essais rapportés. Le diagnostic exact de rejet B10 reste limité par l'incohérence de télémétrie décrite plus haut.

La prochaine décision devrait porter sur une issue d'abstention structurée et sur la propagation des métadonnées OCR disponibles. Aucune modification de production ni activation de B3 n'est recommandée avant revue de ce diagnostic.
