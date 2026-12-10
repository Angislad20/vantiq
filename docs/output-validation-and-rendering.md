# VANTIQ Phase 5.3 — validation des sorties et rendu déterministe

## 1. Verdict

**`VALIDATED_WITH_LIMITATIONS`** pour le périmètre Phase 5.3.

La chaîne contrôle les drafts, bloque les valeurs et citations non autorisées, vérifie les objets de preuve présents dans le contexte, puis construit les citations et la réponse en code déterministe. Les tests du dépôt, Ruff et le benchmark synthétique ont été exécutés. Aucun provider réel ni appel réseau n'a été utilisé.

La validation structurelle et la provenance ne prouvent pas qu'une paraphrase est sémantiquement impliquée par sa source. Toute réponse générée reste soumise à une revue humaine tant qu'aucun mécanisme de validation sémantique évalué n'existe.

## 2. Audit et compatibilité

Les contrats Phase 5.1 et 5.2 ont été réutilisés : `FinancialContext`, `EvidenceReference`, `FinancialValueReference`, `GeneratedClaim`, `GenerationDraft`, `GenerationOutcome` et `FakeProvider`. Les contrats `EvidencePackage` et `MultilingualQAResult` ainsi que les données financières n'ont pas été modifiés.

`FinancialGenerationResult` expose maintenant, en champs optionnels, le `OutputValidationResult` et le `FinalFinancialAnswer`. Le statut `output_rejected` distingue un draft rejeté après la validation Phase 5.1. Les autres modules QA et Financial Engine n'ont pas été modifiés.

## 3. Architecture livrée

```mermaid
flowchart LR
    QA[Financial QA] --> CB[ContextBuilder]
    CB --> FC[FinancialContext]
    FC --> PM[PromptManager FR/EN]
    PM --> FP[FakeProvider]
    FP --> D[GenerationDraft]
    D --> OV[OutputValidator]
    OV --> EV[EvidenceValidator]
    OV --> VV[FinancialValueValidator]
    EV --> CR[CitationRenderer]
    VV --> CR
    CR --> DR[DeterministicRenderer]
    DR --> FA[FinalFinancialAnswer]
```

Les nouveaux modules sont :

- `evidence_validator.py` : vérifie les evidence IDs, leur type, leur statut, leur provenance documentaire, les références métriques et leurs observations sources.
- `value_validator.py` : vérifie la correspondance exacte token/valeur/preuve, le signe, l'unité, la devise, l'échelle fournie, la période, le rôle comparatif et les métadonnées de provenance. Il n'effectue aucune conversion.
- `output_validator.py` : combine les validations avec des résultats structurés `valid`, `valid_with_warnings`, `invalid` ou `blocked`, les erreurs, avertissements, claims acceptées/rejetées et métadonnées d'audit.
- `citation_renderer.py` : construit les références uniquement depuis les `EvidenceReference` autorisées. Les métadonnées absentes restent absentes et une référence partielle est signalée.
- `deterministic_renderer.py` : remplace les tokens par les chaînes exactes autorisées, ajoute unités et citations sources, distingue les types de claims, puis affiche lacunes, contradictions et restrictions de couverture.
- `benchmark_output_validation.py` : exécute le benchmark Phase 5.3 à partir du fixture versionné.

Le pipeline appelle toujours FakeProvider uniquement. `not_answerable` s'arrête sur l'abstention déterministe sans invocation provider. Un budget bloqué ou inutilisable empêche également toute génération. Une sortie invalide ne contient aucun texte de remplacement.

## 4. Règles de validation

| Type de claim | Contrôle principal |
|---|---|
| `published_fact` | Preuve primaire confirmée et reliée à un document; une observation comparative reste identifiée comme telle. |
| `calculated_metric` | Référence d'une métrique Financial Engine autorisée, preuve de type métrique, provenance de la métrique et observations sources présentes dans le contexte. Aucun recalcul. |
| `analytical_finding` | Référence d'un finding analytique existant; ne peut pas être rendu comme un fait documentaire. |
| `interpretation` | Preuves substantielles requises; avertissement explicite de revue sémantique humaine. |
| `hypothesis` | Preuves existantes requises; le renderer l'étiquette toujours comme hypothèse à confirmer. |
| `limitation` | Référence à une lacune, contradiction, réserve ou preuve non confirmée réellement présente. |

Les identifiants inconnus, preuves non primaires pour un fait publié, métriques inconnues, valeurs sans provenance, changements de signe/unité/devise/période, nombres financiers libres et citations libres empêchent le rendu des claims concernées. L'omission d'une lacune ou contradiction du contexte bloque le draft complet.

Les contrôles de langue vérifient le champ `response_language` et utilisent l'heuristique français/anglais déjà présente dans `multilingual_v1`. Un texte assez long et clairement détecté dans une autre langue est bloqué; les textes courts, mixtes ou incertains demandent une revue humaine.

Les citations n'utilisent jamais le texte de citation proposé par le provider. Le renderer conserve le nom/ID du document, la page, l'exercice, la section, le type de preuve, la langue, la méthode d'extraction et les identifiants de documents liés lorsqu'ils sont présents.

## 5. Valeurs et rendu

Le rendu prend `exact_value` comme chaîne source et lui ajoute uniquement l'unité ou devise déjà enregistrée quand elle n'est pas incluse dans la chaîne. Il ne lit pas `normalized_value` pour afficher un montant, ne convertit pas FCFA/kFCFA, et ne retire pas un signe négatif. Les pourcentages, montants par action et montants restent des types de valeur distincts.

Les valeurs conditionnelles ou contradictoires ne sont jamais rendues comme faits ou métriques confirmés. Une cellule vide n'est pas transformée en zéro. Un zéro explicitement publié demeure rendu comme zéro. Une année mentionnée doit concorder avec les années des preuves liées; les années, unités, signes et devises ajoutés par le draft sont contrôlés autour des tokens.

Le texte libre `GenerationDraft.answer` ne devient jamais la réponse finale. Le renderer assemble les claims acceptées dans leur ordre d'origine. Il affiche systématiquement toute lacune ou contradiction présente dans le contexte; si toutes les claims sont rejetées, la réponse finale reste vide et bloquée.

## 6. Audit et confidentialité

L'événement d'audit de sortie contient uniquement l'identifiant de requête, provider, statut, nombres de claims acceptées/rejetées, nombres d'erreurs/avertissements, langue, version de prompt et de contrat, durée et statut final. Il n'enregistre ni texte de prompt, ni claim, ni document, ni montant.

Les textes documentaires restent des données non fiables. Ils ne sont pas copiés automatiquement dans la réponse finale. Les prompts statiques et le flux FakeProvider restent inchangés dans leur rôle.

## 7. Benchmark

Le fixture `financial_generation/fixtures/output_validation_scenarios.json` couvre 31 cas synthétiques, dont les faits publiés, métriques calculées, IDs inconnus, valeurs et périodes modifiées, signes, unités, devises, années réutilisées comme montants, citations/page inventées, contradictions, lacunes, contenu conditionnel, hypothèses mal étiquetées, provenance manquante, langue incorrecte, prompt injection, réponse mal formée, erreur provider et métadonnées de citation partielles.

Résultats de l'exécution :

- Scénarios conformes : **31/31**.
- Scénarios prévus valides rendus : **6/6**.
- Valeurs financières non autorisées acceptées : **0**.
- Citations inventées acceptées : **0**.
- Détection des valeurs modifiées, omissions de contradictions et omissions de lacunes : **100 %** pour les cas synthétiques correspondants.
- Abstention `not_answerable` : **aucun appel provider**, réponse déterministe.
- Les trois sorties benchmark ont été générées deux fois; le test dédié confirme des octets identiques.

Le score structurel global de **6/31** correspond aux six drafts valides rendus parmi les trente et un scénarios, les autres étant volontairement invalides, bloqués ou en erreur provider. Sur les six scénarios valides attendus, l'acceptation est de 100 %. Ces taux décrivent uniquement des fixtures synthétiques et des contrôles mécaniques. La qualité sémantique du FakeProvider ou d'un vrai LLM, la résistance d'un modèle réel aux injections, la latence et le coût sont `NOT_MEASURED`.

Le benchmark indépendant de Phase 5.2 a été relancé après intégration : **24/24 scénarios conformes**, avec zéro valeur financière non autorisée acceptée.

## 8. Vérifications exécutées

- Suite active : `.venv/bin/python -m pytest --ignore=archive -q` — **132 passés**, aucun échec.
- Ruff sur `document_intelligence`, `financial_qa`, `financial_engine`, `multilingual_v1`, `scripts`, `tests` et `financial_generation` — **All checks passed**.
- Tests ciblés Phase 5.3 — **24 passés**, incluant la reproductibilité des sorties.
- Benchmark Phase 5.3 — **31/31**; sorties déterministes.
- Benchmark Phase 5.2 — **24/24**.
- SHA-256 avant/après : **28/28 fichiers de données antérieurs identiques**, aucune différence ni disparition. Les deux fichiers ajoutés sont les résultats Phase 5.3 dans `data/processed/financial_generation/phase5_3/`.
- Dépendances ajoutées : **aucune**. Provider réel/local, SDK, appel API, réseau ou coût : **aucun**.

La suite active exclut le répertoire `archive/`, conformément au périmètre de test utilisé dans les phases précédentes. Aucun test archivé n'est compté dans les 132.

## 9. Limites et suite

La vérification d'identifiants et de provenance ne prouve pas qu'un texte est fidèle au passage source. Les règles de citation libre et de changement d'unité sont des contrôles lexicaux prudents, pas une compréhension sémantique générale. La détection de langue reste une heuristique; une réponse courte ou mixte peut nécessiter une revue humaine. Le budget reste calculé en caractères, sans tokenizer de modèle.

La Phase 5.4 pourra évaluer un premier modèle réel uniquement après approbation séparée, avec confidentialité, coûts et benchmark sémantique explicitement définis. Les contrôles de valeurs, preuves, answerability, unités, signes, périodes, citations et rendu doivent rester déterministes.

**La Phase 5.3 est arrêtée ici. La Phase 5.4 n'a pas commencé.**
