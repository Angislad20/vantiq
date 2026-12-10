# VANTIQ — Phase 5.4.1 : diagnostic du contrat Ollama

**Statut : `VALIDATED_WITH_LIMITATIONS`**

## 1. Résumé

La Phase 5.4.1 corrige le contrat entre le JSON contraint transmis à Ollama, le parseur Python et les validateurs de génération. Les contrats de génération financière et les règles d'autorisation n'ont pas été affaiblis. Les prompts précédents restent présents; le `PromptManager` utilise maintenant les fichiers bilingues versionnés `2.0.0`, avec le même contrat Python `vantiq-financial-generation-1.0.0`.

Le benchmark pilote distingue désormais les tentatives de génération, réponses reçues, réponses contractuellement acceptées, réponses rejetées, erreurs provider, abstentions, sorties rendues et durées. Aucun benchmark réel Ollama n'a été lancé dans cette phase.

## 2. Audit des contrats et références autorisées

L'audit a couvert `GenerationDraft`, `GeneratedClaim`, `_GENERATION_DRAFT_SCHEMA`, `_parse_draft()`, `_parse_claim()`, `OutputValidator`, `EvidenceValidator`, `CitationRenderer` et `DeterministicRenderer`.

`GeneratedClaim` exige un `claim_id` syntaxiquement valide, un type autorisé, un contenu non vide, au moins une preuve, et des références de valeur/métrique au format ID. Un `calculated_metric` exige une référence métrique. Le validateur de génération confronte ensuite chaque référence aux objets présents dans le `FinancialContext`.

Les trois listes du `GenerationDraft` sont des références, pas des chaînes narratives. Leurs autorisations sont :

| Champ | Identifiants autorisés | Contrôle contextuel |
|---|---|---|
| `uncertainties` | `FinancialContext.missing_information_ids` | Le validateur refuse les références absentes et l'omission d'une lacune. |
| `contradictions` | `FinancialContext.contradiction_ids` | Le validateur refuse les références absentes et l'omission d'une contradiction. |
| `limitations` | IDs de preuve autorisés (`allowed_evidence_ids`) | `OutputValidator` exige une preuve de type lacune/contradiction, un statut non confirmé ou une réserve réelle. |

Le format syntaxique commun d'un ID est `^[A-Za-z][A-Za-z0-9_.:-]{0,127}$`. Ce format ne rend pas un ID autorisé à lui seul : le validateur Python vérifie toujours l'appartenance à la liste du contexte.

`EvidenceValidator` vérifie les objets et la provenance de preuves réellement présentes. `OutputValidator` contrôle les IDs de valeurs, jetons, langues, lacunes et contradictions. `CitationRenderer` construit les citations depuis les preuves autorisées; `DeterministicRenderer` ne restitue que les claims acceptées et les valeurs issues des références. Ces contrôles restent structurels et de provenance : ils ne prouvent pas l'équivalence sémantique entre chaque phrase et sa source.

## 3. Corrections apportées

### Schéma et parseur

- Le JSON Schema décrit maintenant les IDs avec la même expression régulière que les contrats Python; `evidence_ids` doit contenir au moins une référence.
- Les champs de claim et de draft marqués obligatoires par le schéma sont aussi obligatoires dans le parseur. Le parseur ne remplace plus silencieusement les listes/champs manquants par des valeurs par défaut.
- Les champs inconnus, les types invalides, les types de claim non autorisés, les IDs mal formés, les claims sans preuve et les métriques sans référence reçoivent des diagnostics distincts.
- Une liste contenant du texte libre est rejetée si ce texte ne respecte pas le format d'ID; les IDs syntaxiquement valides mais non autorisés sont ensuite rejetés contre les allow-lists du `FinancialContext`.
- Les prompts FR/EN `2.0.0` précisent les champs JSON requis, les IDs autorisés pour chaque liste, les références de métriques, les jetons financiers exacts, l'abstention et le caractère non fiable des documents. Aucun nouvel ID de preuve ou type de claim n'a été ajouté.

### Diagnostics et confidentialité

Les erreurs internes comprennent notamment `draft_json_invalid`, `draft_required_field_missing`, `claim_evidence_missing`, `claim_type_invalid`, `reference_id_invalid`, `claim_metric_reference_missing`, `draft_field_type_invalid` et `draft_field_value_invalid`. Elles ne contiennent qu'une catégorie et, si disponible, un nom de champ. Elles ne contiennent ni valeur, ID fautif, prompt ni contenu de réponse.

Les journaux structurés ne consignent que l'ID de requête, le fournisseur, la catégorie, le champ et les compteurs techniques. Les erreurs provider détaillées demeurent dans le résultat interne d'orchestration; le résultat final présenté par le pipeline utilise le code générique `GENERATION_BLOCKED` et ne restitue aucun texte brut du modèle.

### Compteurs et durées du benchmark

Les colonnes du benchmark distinguent les appels `/api/chat` tentés des réponses HTTP reçues. Les vérifications préalables d'inventaire local `/api/tags` ne sont pas comptées comme des appels de génération. Un statut HTTP en erreur compte comme réponse reçue puis rejetée; un timeout réseau sans réponse n'augmente pas le compteur de réponses.

- `valid_response_count` : réponse ayant produit un draft parsé et accepté par la validation de génération et de contexte, avant le `OutputValidator` final.
- `rejected_response_count` : réponses reçues rejetées au parsing, au contrat ou à la validation du contexte. Un rejet complet au `OutputValidator` est aussi compté séparément comme `output_rejected_generation_count`.
- `provider_error_count` compte les échecs de génération par scénario, pas les tentatives individuelles.
- `abstention_count`, `rendered_generation_count`, `context_window_error_count` et `context_budget_error_count` restent distincts.
- `provider_elapsed_ms` est le temps mural dans le provider (préparation, inventaire local, appel et parsing); les erreurs y conservent leur durée réelle mesurée.
- `generation_duration_ms` est la durée rapportée par Ollama (`total_duration`) et reste vide lorsqu'elle n'est pas fournie.
- `pipeline_duration_ms` mesure séparément l'appel complet à `FinancialGenerationPipeline.generate()`.
- Les latences nulles ou absentes ne contribuent pas aux statistiques des appels ayant une latence mesurée positive.

## 4. Compatibilité et limites

Les champs de télémétrie ajoutés à `ProviderResponse`, `ProviderCallError` et `GenerationOutcome` ont des valeurs par défaut pour préserver les appels existants. Le contrat `GenerationDraft` n'a pas été modifié. FakeProvider reste la sélection par défaut; Ollama reste opt-in. Aucun SDK, téléchargement de modèle, API ou accès réseau supplémentaire n'a été ajouté.

Les modules adaptés sont `financial_generation/contracts.py`, `provider.py`, `ollama_provider.py`, `orchestrator.py`, `pipeline.py`, `prompt_manager.py` et `benchmark_ollama.py`. Les prompts `fr_v2.md` et `en_v2.md` ainsi que les tests de contrat Phase 5.4.1 ont été ajoutés; les tests Ollama existants et l'assertion de version du prompt dans la suite Phase 5.2 ont été ajustés. Les deux seuls nouveaux rapports sont ce diagnostic et le rapport de tests.

La validation sémantique demeure une revue humaine. Le schéma JSON du provider est une contrainte de génération, mais la validation Python reste la décision d'acceptation. Les tests utilisent le transport simulé; ils ne démontrent pas le comportement d'un modèle réel ni la conformité JSON de chaque modèle Ollama.

La suite complète a été exécutée avec `archive/` exclu. Le seul test ignoré est l'intégration facultative avec le service Ollama réel. Le benchmark complet de Phase 5.4 n'a pas été exécuté, conformément à la consigne de ne pas le lancer avant validation du contrat et des tests.

## 5. Intégrité des données et conclusion

Avant et après le travail, les empreintes SHA-256 ont été comparées pour les **35 fichiers existants** sous `data/` (sources brutes, données traitées et références) : **35 identiques, 0 différence, 0 fichier non vérifié**. Aucun calcul financier ni fichier de données historique n'a été modifié.

La correction du contrat est validée par la suite hors archive et Ruff. Le provider Ollama n'est pas encore validé sur un vrai modèle; les résultats de qualité, latence et mémoire du pilote restent à établir lors du benchmark séparé, après choix explicite d'un modèle déjà installé.
