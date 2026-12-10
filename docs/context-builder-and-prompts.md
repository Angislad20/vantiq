# VANTIQ Phase 5.2 — Context Builder, prompt management and benchmark

## 1. Résumé

La Phase 5.2 ajoute le pont déterministe entre les résultats Financial QA et les contrats de génération Phase 5.1. Le système prépare un contexte à partir d'un `EvidencePackage` ou d'un `MultilingualQAResult`, applique une allow-list, conserve les statuts et la provenance disponibles, associe les valeurs numériques à des références vérifiables et contrôle le budget de contexte.

Le flux reste fermé et local : **FakeProvider est le seul fournisseur admis**. Aucun appel API, SDK, service local, dépendance, accès réseau ou coût n'est ajouté. Aucun moteur de traduction, renderer de citations ou validator sémantique complet n'est introduit.

## 2. Audit et données d'entrée

Le builder utilise les structures effectivement présentes dans `financial_qa.evidence_models` : observations structurées, métriques du Financial Engine, passages primaires, constats analytiques, contradictions, lacunes, statuts d'answerability, langues et métadonnées source.

Pour une observation, les champs QA fournissent notamment `raw_value`, `amount_xof`, `percentage_value`, `per_share_xof`, `unit_label`, `missing_status`, la période, le document, la page, le statut de vérification et le statut épistémique. Le builder ne consulte aucun CSV, PDF ou index supplémentaire pour compléter un package. La valeur source est `raw_value`; `amount_xof` reste une métadonnée normalisée fournie par le QA. Les unités et facteurs d'échelle ne sont renseignés que pour des libellés explicites reconnus (`FCFA`/`XOF`, milliers, millions et devises explicitement codées). Le builder ne convertit aucun montant.

Les métriques sont copiées depuis `MetricEvidence.metric_value` et conservent leur unité, formule, statut et identifiants d'observations d'entrée. Aucun ratio n'est recalculé. Les valeurs tirées des enregistrements de contradiction restent distinctes, avec leur source A, source B, écart déclaré et statut de résolution.

## 3. Architecture et flux

```mermaid
flowchart LR
    QA[FinancialQAOrchestrator] --> EP[EvidencePackage]
    ML[MultilingualFinancialQA] --> MR[MultilingualQAResult]
    EP --> CB[ContextBuilder]
    MR --> CB
    CB --> FC[FinancialContext]
    FC --> B[Budget déterministe]
    B --> PM[PromptManager FR / EN]
    PM --> ORCH[GenerationOrchestrator]
    ORCH --> FP[FakeProvider uniquement]
    FP --> VD[Validation Phase 5.1]
```

Les interfaces QA restent inchangées. Le builder ne rétrograde ni ne promeut l'answerability. Les identifiants des observations, métriques, passages, constats, contradictions et lacunes restent ceux du package. Une allow-list explicite peut réduire les preuves; un identifiant absent du package est rejeté et les contradictions/lacunes ne peuvent pas être écartées par cette liste.

`FinancialGenerationPipeline` assemble le builder, le prompt statique, le registre et l'orchestrateur. Il refuse tout provider qui n'est pas une instance `FakeProvider`. Une réponse `not_answerable` passe par l'abstention déterministe sans accès au registre ni invocation provider. Un contexte répondable vide ou dont le contenu critique dépasse le budget n'est pas envoyé au provider.

## 4. Contrats et rapprochement des valeurs

Les contrats Phase 5.1 demeurent compatibles; des champs optionnels ont été ajoutés à `EvidenceReference`, `FinancialValueReference`, `DocumentLanguage`, `EvidenceLanguage` et `FinancialContext` pour conserver la provenance étendue et les pertes de couverture.

Chaque `FinancialValueReference` porte un jeton stable `[[VALUE:<value_ref>]]`, l'identifiant de preuve, la valeur exacte, l'unité source, la devise explicite lorsqu'elle est connue, la période, la provenance, les statuts, les observations sources et le facteur fourni ou déterminé par une unité reconnue. Pour une observation, `exact_value` et `original_value` conservent la chaîne source; le champ normalisé existant reste distinct. Les pourcentages et montants par action restent des types séparés. Les observations comparatives sont marquées `comparative`.

Les cellules vides, tirets, chaînes illisibles, valeurs sans preuve numérique et unités non confirmées ne deviennent jamais des références numériques. Une valeur conditionnelle ou contradictoire conserve son jeton et son statut, mais le validateur mécanique Phase 5.1 ne l'accepte que dans une claim `hypothesis` ou `limitation`; les claims `published_fact` et `calculated_metric` exigent des preuves confirmées. Cette règle de type ne prouve pas la fidélité sémantique du texte, qui reste à évaluer.

Les références métriques pointent uniquement vers des `calculated_metric` présents dans le contexte. Les observations d'entrée de chaque métrique sont conservées comme provenance; elles ne sont ni relues ni recalculées. Les contradictions produisent des références séparées pour les deux valeurs sources et l'écart documenté, sans arbitrage automatique.

## 5. Filtrage des preuves et contenu non fiable

Les seules preuves projetées sont celles présentes dans les tableaux QA transmis au builder. Les catégories restent distinctes : `published_fact` pour observations et passages primaires, `calculated_metric` pour le Financial Engine, `analytical_finding` pour les constats, et des catégories séparées pour contradiction et lacune.

Chaque `EvidenceReference` est marqué `untrusted_content=True`. Les nombres des extraits documentaires qui ne peuvent pas être reliés sans ambiguïté à une observation autorisée sont masqués dans le texte préparé; le texte d'origine demeure accessible dans le package source via son identifiant de preuve. Les valeurs mappées sont exposées sous forme de tokens dans le contexte. Le prompt statique est transmis séparément du contenu documentaire; aucun texte de preuve n'est interpolé dans les instructions système.

Les langues de question, document, preuve et réponse restent distinctes. Une absence de métadonnée linguistique devient `unknown`; la langue de la question n'est jamais substituée à celle d'un document ou d'une preuve. La réponse doit être explicitement `fr` ou `en` si le résultat QA ne la précise pas.

## 6. Budget déterministe

`ContextBudget` limite le nombre de caractères JSON sérialisés, la longueur de texte par preuve et le nombre de preuves. L'estimation est reproductible, mais **n'est pas une estimation exacte de tokens d'un modèle**. L'ordre est stable : contradictions et lacunes protégées, preuves demandées, métriques, preuves documentaires primaires et constats analytiques.

Les textes facultatifs peuvent être tronqués; les preuves exclues, textes tronqués et identifiants complets sont consignés dans `ContextBudgetReport`. Le contexte fournit aussi un avertissement compact de perte de couverture. Les contradictions et lacunes ne sont jamais retirées ou tronquées. Si leur contenu obligatoire dépasse le budget, `budget_respected=False` et le pipeline n'appelle pas le FakeProvider.

## 7. Prompts versionnés

`PromptManager` charge les fichiers statiques `financial_generation/prompts/fr_v1.md` et `en_v1.md`, identifiés par `prompt_id`, version `1.0.0` et version du contrat `GenerationDraft`. Les prompts couvrent les six types de claims existants, les valeurs tokenisées, les citations par identifiants autorisés, les langues, l'abstention, les lacunes, les contradictions et les instructions hostiles dans le contexte.

Ils ne créent aucun champ concurrent au contrat `GenerationDraft`. Aucun moteur de prompt dynamique ni appel de modèle n'est actif.

## 8. Benchmark

Le fixture `financial_generation/fixtures/context_generation_scenarios.json` contient 24 scénarios synthétiques : faits publiés, métrique et tendance, contradiction, lacune, abstention, français/anglais/interlingue, montants FCFA/kFCFA et USD, montant négatif, zéro explicite, montant par action, conditionnel, unité inconnue, OCR à revoir, prompt injection, valeur absente/illisible, comparaison et dépassement du budget critique.

Le runner `python -m financial_generation.benchmark` génère :

- `data/processed/financial_generation/phase5_2/phase5_2_benchmark_results.csv`
- `data/processed/financial_generation/phase5_2/phase5_2_benchmark_summary.json`
- `docs/context-generation-benchmark.md`

Le benchmark vérifie la validité des liens preuve/valeur, le maintien des contradictions et lacunes, le comportement du budget, l'intégrité des langues, l'abstention sans provider, la validité structurelle des drafts FakeProvider et le rejet d'un nombre financier non autorisé. Les réponses FakeProvider sont prédéfinies. Le benchmark ne mesure ni la qualité sémantique d'un modèle réel, ni la résistance d'un modèle réel aux injections.

## 9. Sécurité, limites et Phase 5.3

- Aucun réseau, SDK, provider réel/local, secret ou dépendance nouvelle.
- Les preuves documentaires restent des données non fiables, jamais des instructions.
- Les valeurs et preuves restent soumises au validateur déterministe Phase 5.1.
- Le validateur ne prouve pas qu'une paraphrase est sémantiquement impliquée par sa source.
- Il n'y a pas encore de serializer provider, renderer de citations, vérification sémantique complète ni benchmark de modèle réel.
- Le texte numérique masqué doit être relié à un jeton autorisé avant d'être formulé en chiffre; le package QA original reste la référence documentaire.

La Phase 5.3 pourra construire le serializer/renderer de citations et un validator de sortie plus complet, en conservant les contrats et contrôles déterministes introduits ici. Aucun travail Phase 5.3 n'est inclus.

## 10. Vérifications

Vérifications exécutées :

- Suite `pytest --ignore=archive -q` : **108 passed**, aucun échec ni test ignoré.
- Tests ciblés Phase 5.2 : **25 passed**; les tests Phase 5.1 et Phase 5.2 combinés : **59 passed**.
- Ruff sur `document_intelligence`, `financial_qa`, `financial_engine`, `multilingual_v1`, `scripts`, `tests` et `financial_generation` : **All checks passed**.
- Benchmark synthétique : **24/24 scénarios conformes**, 21 drafts FakeProvider valides, 2 abstentions sans appel provider, un blocage pour contexte critique trop volumineux, zéro valeur financière non autorisée acceptée.
- Reproductibilité benchmark : SHA-256 identiques après deux générations consécutives des trois sorties.
- Intégrité des données historiques : **26/26** fichiers présents dans `data/raw` et `data/processed` avant l'implémentation ont conservé leur SHA-256. Les deux CSV/JSON du benchmark sont de nouveaux fichiers Phase 5.2.
- Dépendances, appels API et accès réseau : aucun ajouté ni exécuté.

## Verdict

**`VALIDATED_WITH_LIMITATIONS`** pour le périmètre Phase 5.2. Les contextes, mappings, budgets, prompts statiques et parcours FakeProvider sont reproductibles et couverts. La fidélité sémantique, la résistance d'un vrai LLM aux injections, le coût/latence fournisseur et le tokenizer réel restent non mesurés. La Phase 5.3 n'a pas commencé.
