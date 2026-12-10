# VANTIQ — Phase 4.3 : Documentation Technique — Architecture de Recherche & Évaluation

## 1. Objectif et périmètre

La Phase 4.3 dote VANTIQ d'une couche de **récupération documentaire déterministe (retrieval)** destinée aux analystes Private Equity, M&A et Investment Banking, **sans génération de réponses par un LLM, sans chatbot, sans recalcul de ratios financiers et sans base vectorielle**.

Conformément aux décisions validées à l'issue de l'audit préalable :
1. **Architecture à double index strictement séparé (`DualIndexRetriever`) :**
   - **Index primaire (`source_kind = "primary_document"`) :** construit en lecture seule sur les **25 chunks** issus des états financiers originaux FILTISAC CI 2022, 2023 et 2024 (`data/processed/document_intelligence/document_chunks.jsonl`).
   - **Index analytique (`source_kind = "analytical_finding"`) :** construit en lecture seule sur les **12 anomalies** du registre Phase 1 (`ANOM-A001` à `ANOM-A012` depuis `data/processed/phase1/extraction_anomalies.csv`) et les **4 dossiers d'investigation** Phase 2.1 (`ISSUE-CASH-2023`, `ISSUE-SIGN-DEBT-2024`, `ISSUE-UNIT-APPROP-22-23`, `ISSUE-NI-BRIDGE-2024` depuis `archive/phase2_1/anomaly-investigation.md`).
   - Les deux index ne sont **jamais fusionnés** : chaque résultat porte explicitement sa nature (`source_kind`), son niveau de fiabilité (`reliability_level`) et sa mention d'autorité (`authority_notice`). Une conclusion analytique VANTIQ n'est jamais présentée comme un fait directement publié dans un état financier.
2. **Grain de recherche conservé :** le chunk structurel de la Phase 4.2 demeure l'unité de récupération primaire.
3. **Zéro dépendance externe ajoutée :** BM25 Okapi, normalisation morphologique française, jonction des montants à espaces, lexique financier versionné et évaluation graduée sont implémentés en Python pur.

---

## 2. Composants logiciels et livrables

| Type | Chemin | Rôle |
| --- | --- | --- |
| Modèles | `document_intelligence/retrieval_models.py` | Contrats immuables : `RetrievalFilters`, `AnalyticalRecord`, `RetrievedPassage`, `IndexRetrievalResponse`, `DualRetrievalResponse`, `BenchmarkQuestion`. |
| Moteur | `document_intelligence/retriever.py` | Indexation BM25 Okapi, normalisation FR, lexique financier `FINANCIAL_SYNONYM_LEXICON_V1`, 7 variantes (`V0a` à `V5`), filtres métadonnées, drapeaux de sensibilité et règle d'abstention. |
| Évaluateur | `document_intelligence/retrieval_evaluator.py` | Calcul séparé des métriques sur l'index primaire et sur l'index analytique, taxonomie des causes d'échec, CLI reproductible. |
| Benchmark | `data/reference/retrieval/filtisac_retrieval_benchmark.json` | 36 questions d'analyste annotées (7 catégories, pertinence graduée 2/1, extraits littéraux vérifiés mot pour mot, incertitudes attendues). |
| Résultats | `data/processed/document_intelligence/retrieval_evaluation_results.csv` | 504 évaluations individuelles (`7 variantes × 2 index × 36 questions`). |
| Rapport | `data/processed/document_intelligence/RETRIEVAL_EVALUATION_REPORT.md` | Tableaux comparatifs complets, limites statistiques et recommandation d'architecture. |
| Tests | `document_intelligence/tests/test_retrieval.py` | Tests unitaires et d'intégration couvrant recherche exacte, synonymes, filtres, abstention, séparation des index, cas sensibles et reproductibilité. |

---

## 3. Fonctionnement de la variante canonique `V4_bm25_metadata_aware`

1. **Tokenisation financière française (`tokenize_french_financial`) :**
   - Concaténation non destructive des montants séparés par espaces (`18 862 687` → `18862687` conservé aux côtés de `18`, `862`, `687`).
   - Suppression des signes diacritiques, découpage des élisions (`d'affaires` → `affaire`), retrait des mots grammaticaux (`FRENCH_STOPWORDS`) et normalisation morphologique légère déterministe (pluriels, masculin/féminin `-ier`/`-iere`, participes).
2. **Lexique financier explicite (`FINANCIAL_SYNONYM_LEXICON_V1`) :**
   - Expansion pondérée à `0.55` (contre `1.00` pour les termes littéraux) couvrant les correspondances SYSCOHADA / M&A (`EBITDA`/`EBE` ↔ `excédent brut d'exploitation`, `CA` ↔ `chiffre d'affaires`, `cashflow`/`TFT` ↔ `tableau de flux de trésorerie`, `amortissements` ↔ `amort.`, `auditeurs`/`CAC` ↔ `commissaires aux comptes`, `endettement` ↔ `dettes financières`, etc.).
   - Pondération réduite (`0.18`) des termes de cadrage génériques (`montant`, `état`, `document`, `colonne`, `comparatif`) lorsqu'un terme métier discriminant est présent, afin d'éviter le biais de longueur BM25 en faveur des chunks très courts (ex. tableau d'affectation de 17 mots titré `MONTANTS`).
3. **Filtres et indices de métadonnées :**
   - Filtres stricts via `RetrievalFilters` (`entity_id`, `fiscal_years`, `include_comparative_years`, `document_ids`, `section_query`, `content_types`, `needs_human_review`).
   - En l'absence de filtre manuel, détection des années (`2021`–`2024`) et indices de sections dans la question : bonus aux chunks de l'exercice primaire (`× 1.35`) ou couvrant l'exercice en comparatif (`× 1.12`, indispensable pour `2021` hébergé dans le PDF `2022`), pénalité aux exercices non sollicités (`× 0.40`).
4. **Règle d'abstention explicite (`no_relevant_result = true`) :**
   - La couverture thématique pondérée par l'IDF (`query_idf_coverage`) est calculée **hors nom d'émetteur (`FILTISAC`) et hors millésimes (`2021`–`2025`)**.
   - Ainsi, une question hors corpus contenant `"FILTISAC"` et `"2024"` (ex. *« Quel est l'effectif salarié par usine chez FILTISAC en 2024 ? »* ou *« Quel est le cours de bourse BRVM ? »*) obtient une couverture thématique nulle (`< 16 %`) et déclenche `no_relevant_result = true` (`results = ()`) avec un motif explicite.

---

## 4. Garde-fous sur les cas sensibles

Chaque `RetrievedPassage` expose systématiquement ses indicateurs de prudence (`sensitivity_flags`) :
- `ocr_needs_human_review` : propagé sur l'intégralité des chunks du scan 2023 (`reliability_level = "primary_ocr_needs_human_review"`).
- `non_authoritative_table_for_calculations` : attaché à tous les tableaux financiers, avec `authority_notice` rappelant que seuls `filtisac_financial_data_clean.csv` et `financial_engine/` font foi pour les chiffres et ratios.
- `unconfirmed_unit` : signalé sur les tableaux d'affectation 2022 et 2023 ainsi que sur `ANOM-A008`, `ANOM-A009` et `ISSUE-UNIT-APPROP-22-23` (`provisional_hypothesis_unconfirmed`).
- `contains_dash_or_blank_never_zero` : signalé dès qu'un tableau comporte un tiret (`-`) ou une cellule vide.
- `cross_document_discrepancy_exposed` : signalé sur les états affectés par un écart inter-états ou inter-documents (`A001`–`A007`), sans aucune correction automatique.
- `analytical_conclusion_not_published_fact` : attaché à 100 % des entrées de l'index analytique.

---

## 5. Synthèse de l'évaluation et décision sur le vectoriel / hybride

Sur le benchmark de **36 questions** (`31` répondables totalement ou partiellement + `5` hors corpus) :
- **Index primaire (`25 chunks`) :** la variante `V4_bm25_metadata_aware` atteint **`P@1 = 0.9355`**, **`R@5 = 0.9597`**, **`Grade2_Recall@5 = 0.9892`**, **`MRR = 0.9677`**, **`nDCG@5 = 0.9476`**, **`Doc_Accuracy@1 = 1.0000`**, **`Sensitivity_Flags@5 = 1.0000`**, **`Abstention = 5/5 (100 %)`** et **`0/31` fausse abstention**, contre `MRR = 0.1973` pour la baseline aléatoire `V0a` et `40 %` d'abstention seulement pour la baseline métadonnées `V0b`.
- **Index analytique séparé (`16 constats`, `20` questions ciblées) :** `V4` atteint **`P@1 = 0.8000`**, **`R@3 = 0.9000`**, **`R@5 = 0.9500`**, **`MRR = 0.8600`** et **`0/20` fausse abstention** (spécificité d'abstention de `43,75 %` sur les 16 questions purement factuelles qui partagent des termes comptables avec le registre d'anomalies — ce qui justifie pleinement la séparation des deux index).

**Décision architecturale : conserver `BM25 + lexique financier + métadonnées (V4)` sans ajout de recherche vectorielle ni hybride à ce stade.**  
Aucun échec de type `vocabulary_gap_semantic` non résolu n'est observé sur `V4` ; les seules limites restantes tiennent à l'absence physique des annexes dans les 3 PDF synthétiques, à une ligne détruite par le scan 2023 (`srrr 9077`, compensée par le comparatif 2024 et les observations structurées), et à la compétition intra-page lorsqu'une question cible simultanément 4 blocs du même PDF 2024 (`Q24`). La réouverture d'une architecture hybride `BM25 + embeddings` ne sera pertinente que lorsque le corpus dépassera ~500 chunks narratifs longs avec `>= 10 %` d'échecs sémantiques mesurés.

## 6. Commandes d'exécution

```bash
# Évaluation complète des 7 variantes sur les deux index séparés
.venv/bin/python -m document_intelligence.retrieval_evaluator

# Tests unitaires et d'intégration Phase 4.3
.venv/bin/pytest -v document_intelligence/tests/test_retrieval.py
```
