# VANTIQ — Phase 4.4 : Documentation Technique — Evidence Grounding & Financial Q&A

## 1. Objectif et positionnement dans l'architecture

La Phase 4.4 construit une couche d'orchestration déterministe (**zéro LLM, zéro chatbot, zéro interface utilisateur, zéro recalcul de ratios**) chargée de transformer une question d'analyste Private Equity / M&A en un **`EvidencePackage` complet, vérifié et auditable**.

Architecture retenue dans un package dédié `financial_qa/` (préservant l'indépendance totale entre `financial_engine/` et `document_intelligence/`) :

```text
Question analyste
   ├──► [1. question_classifier.py]  ClassifiedIntent (7 catégories, entité, exercices, ambiguïtés, unresolved_terms)
   ├──► [2. source_router.py]        RoutingPlan déterministe (priorité financial_engine, séparation primary/analytical)
   ├──► [3. evidence_builder.py]     EvidenceStore (lecture seule) -> Observation + MetricRecord + Passages + Checks + Analyse
   │                                 + Détection des contradictions & lacunes (5 statuts épistémiques)
   └──► [4. qa_orchestrator.py]      Décision d'Answerability (fully / partially / not_answerable) -> EvidencePackage
```

---

## 2. Classification déterministe des questions (`question_classifier.py`)

Le classificateur retourne un objet immuable `ClassifiedIntent` couvrant les 7 catégories canoniques :
- `financial_metric` : grandeurs publiées (`filtisac_financial_data_clean.csv`).
- `financial_ratio` : ratios, marges et agrégats calculés (`financial_engine/`).
- `financial_trend` : évolutions temporelles multi-exercices.
- `document_fact` : faits documentaires, provenance, unités imprimées, mentions légales.
- `analytical_finding` : anomalies (`A001`–`A012`), contrôles Phase 2 et investigations (`ISSUE-*`).
- `cross_source_analysis` : explications causales (`« Pourquoi… »`), réfutations évaluatives (`« Peut-on conclure que… »`), analyses pro forma post-distribution.
- `data_availability` : inventaire des lacunes et limites de complétude pour due diligence.

**Prudence face aux ambiguïtés et hors-corpus :**
- Les concepts polysémiques employés seuls (*« la marge »*, *« la dette »*, *« la rentabilité »*, *« la liquidité »*) et les requêtes de grandeurs ponctuelles sans exercice déclenchent `is_ambiguous = True` sans arbitrage silencieux.
- Les entités tierces (*Sonatel*, *SGBCI*, etc.), exercices hors plage `2021–2024` et sujets absents des états synthétiques (*cours BRVM*, *PER*, *effectifs*, *litiges*, *Capex brut*, *échéancier < 12 mois*) sont consignés dans `entity_status`, `out_of_scope_years` et `unresolved_terms`.

---

## 3. Routage des sources et dossier de preuves (`source_router.py`, `evidence_models.py`, `evidence_builder.py`)

### Règles strictes d'autorité
1. **Aucun recalcul financier :** `EvidenceStore` lit directement `data/processed/financial/financial_metrics.csv` (`192` lignes validées) et vérifie l'absence de dérive dans la suite de tests.
2. **Séparation stricte `primary_document` vs `analytical_finding` :** l'orchestrateur interroge séparément `DualIndexRetriever.search_primary()` et `DualIndexRetriever.search_analytical()` tout en filtrant les constats analytiques hors sujet sur les questions ponctuelles.
3. **Cinq statuts épistémiques sur chaque élément :** `confirmed`, `conditional`, `unconfirmed`, `contradictory`, `absent_from_corpus`.
4. **Détection explicite des contradictions (`ContradictionRecord`) :**
   - Écarts inter-états et inter-documents (`A001`–`A007`, `A010`, `A012`) préservés sans correction ;
   - Écart de 2 kFCFA sur la trésorerie 2023 (`ISSUE-CASH-2023`) ;
   - Signe négatif de `Nouv. Emprunts` 2024 (`-661 845 kFCFA`, `ISSUE-SIGN-DEBT-2024`) ;
   - Contradiction entre prémisse d'une amélioration opérationnelle en 2024 et recul des indicateurs d'exploitation (`CONTR-EVAL-OP-PERF-2024`).
5. **Détection explicite des lacunes (`MissingInformationRecord`) :**
   - Cause économique du Résultat HAO 2024 (`GAP-ECONOMIC-CAUSE-HAO-2024`) ;
   - Unité non confirmée des tableaux d'affectation 2022–2023 (`GAP-UNIT-APPROPRIATION-2022-2023`) ;
   - Nature pro forma et absence de comptes 2025 pour la trésorerie post-distribution 2024 (`GAP-PRO-FORMA-POST-DIST-2024`) ;
   - Ratios `unavailable`/`excluded` et 35 contrôles Phase 2 `not_executable`.

---

## 4. Logique d'Answerability et résultats sur 16 scénarios réalistes

`decide_answerability()` ne repose jamais sur le seul score BM25. Un résultat n'est classé `fully_answerable` que si toutes les preuves requises par l'intention convergent sans lacune causale ni verrou d'unité non confirmée :
- **16 / 16 exactitude de `question_type`** et **16 / 16 exactitude d'`answerability_status`** :
  - `fully_answerable` (**7**) : `QA-01` (CA 2024), `QA-02` (marge EBITDA 2024), `QA-03` (évolution CA 2022–2024 + `A001`), `QA-05` (anomalie trésorerie 2023 `A006`), `QA-06` (signe nouveaux emprunts 2024), `QA-08` (inventaire des lacunes due diligence), `QA-10` (réfutation de l'amélioration opérationnelle 2024).
  - `partially_answerable` (**6**) : `QA-04` (hausse RN 2024 : pont prouvé mais cause HAO absente), `QA-07` (unité affectations 2022–2023 non confirmée), `QA-09` (trésorerie pro forma post-distribution 2024), `QA-11` / `QA-12` / `QA-13` (questions ambiguës sur marge, dette, CA sans année).
  - `not_answerable` (**3**) : `QA-14` (cours BRVM / PER), `QA-15` (Sonatel), `QA-16` (exercice 2025).

## 5. Reproduction et livrables générés

```bash
# Évaluation déterministe Phase 4.4 -> data/processed/financial_qa/
.venv/bin/python -m financial_qa.qa_orchestrator

# Tests unitaires et d'intégration Phase 4.4
.venv/bin/pytest -v financial_qa/tests
```

Sorties générées : `data/processed/financial_qa/evidence_qa_evaluation.csv`, `data/processed/financial_qa/EVIDENCE_QA_REPORT.md` et `data/processed/financial_qa/evidence_packages.jsonl`.
