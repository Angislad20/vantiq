# VANTIQ — Intelligence Documentaire (`document_intelligence`)

Ce document consolide l'architecture d'ingestion documentaire (Phases 4.1 et 4.1.1) et prépare la future couche de chunking et de RAG (Phase 4.2+, non encore implémentée).

## 1. Architecture du module

Le module `document_intelligence/` est indépendant du moteur financier et traite tout répertoire de PDF par entité (`entity_id`, `entity_name`) :
- `models.py` : schémas typés `DocumentMetadata`, `PageExtraction`, `OCRConfig`, `ValidationIssue`, colonnes CSV canoniques.
- `extractor.py` : ouverture directe PyMuPDF (`fitz`), lecture du nombre réel de pages (`pdf_page_count`), détection multi-signaux du besoin OCR, exécution OCR Tesseract français (`fra`), séparation stricte `raw_text` / `normalized_text`, export PNG 300 dpi pour revue visuelle.
- `quality.py` : contrôles qualité automatisés (PDF illisible/vide, couverture incomplète, pages sans texte, distinction stricte entre doublons de fichiers `duplicate_file` et doublons de pages `duplicate_page`, confiance OCR faible).
- `inventory.py` : orchestration complète, génération déterministe des livrables dans `data/processed/document_intelligence/`.
- `__main__.py` : point d'entrée CLI (`.venv/bin/python -m document_intelligence`).

## 2. Identité stable et couverture de pages

Chaque document reçoit un identifiant stable dérivé de l'entité, de l'exercice et des 8 premiers caractères de son empreinte SHA-256 :
`DOC-<ENTITY_ID>-FY<YEAR>-<SHA256[:8]>`

Les champs de couverture suivants sont calculés directement depuis le fichier PDF :
- `pdf_page_count` : nombre réel de pages du PDF.
- `pages_processed` : nombre de pages effectivement parcourues.
- `pages_with_text` : pages ayant produit du texte (natif ou OCR).
- `pages_requiring_ocr` : pages orientées vers Tesseract.
- `pages_failed` : pages en échec d'extraction.
- `page_coverage_ratio = pages_processed / pdf_page_count`.

**Règle stricte :** un document dont `pages_processed < pdf_page_count` ou `pages_failed > 0` ne peut jamais recevoir le statut `ingested` ; il est marqué `partial_coverage` ou `failed`.

## 3. Détection multi-signaux OCR et configuration française (`fra`)

Le seuil historique de 50 caractères n'est plus utilisé seul. La décision `pymupdf_native` vs `ocr_tesseract` combine cinq signaux :
1. Longueur du texte natif extrait (`native_char_count`).
2. Ratio de caractères anormaux (`abnormal_char_ratio`).
3. Présence de caractères de remplacement Unicode (`\ufffd`, `replacement_char_count`).
4. Qualité apparente du texte (proportion alphanumérique / structure).
5. Couverture graphique de la page (`image_area_ratio` : détecte les scans pleine page tout en préservant les pages natives contenant des tableaux compacts).

**Configuration OCR vérifiée :**
- Moteur : **Tesseract 5.3.4** (`--tessdata-dir /usr/share/tesseract-ocr/4.00/tessdata --psm 6`), résolution **300 dpi**.
- Langue principale : **`fra`** (modèle `fra.traineddata` vérifié dans `/usr/share/tesseract-ocr/4.00/tessdata` ; aucune langue n'est prétendue si son modèle n'est pas installé).
- Métriques enregistrées par page OCR : `ocr_language`, `ocr_engine_version`, `ocr_dpi`, `ocr_mean_confidence`, `ocr_word_count`, `ocr_low_conf_word_ratio` (`< 65 %`), `needs_human_review`, `visual_render_path`.
- **Principe de prudence :** une confiance OCR élevée ne vaut jamais validation humaine du contenu chiffré.

## 4. Séparation `raw_text` vs `normalized_text`

Le fichier `data/processed/document_intelligence/extracted_pages.jsonl` conserve systématiquement deux champs distincts pour chaque page :
- `raw_text` : sortie exacte, non altérée, de PyMuPDF ou Tesseract.
- `normalized_text` : normalisation Unicode NFC et nettoyage léger des espaces/fins de ligne (`normalization_applied`), sans jamais écraser `raw_text`.

## 5. Résultats actuels sur le corpus FILTISAC CI

| Document ID | Exercice | Pages réelles | Couverture | Méthode | Langue OCR | Conf. moyenne | Mots `< 65 %` | Statut | Revue humaine |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `DOC-FILTISAC_CI-FY2022-F3828776` | 2022 | `1 / 1` | `100 %` | `pymupdf_native` | — | — | — | `ingested` | Non |
| `DOC-FILTISAC_CI-FY2023-1DE181E5` | 2023 | `1 / 1` | `100 %` | `ocr_tesseract` | `fra` | `85,25 %` | `9,94 %` (`50/503`) | `needs_human_review` | **Oui** |
| `DOC-FILTISAC_CI-FY2024-AC9B3CF0` | 2024 | `1 / 1` | `100 %` | `pymupdf_native` | — | — | — | `ingested` | Non |

- Le passage de `eng` (Phase 4.1) à `fra` (Phase 4.1.1) sur le scan 2023 a amélioré la confiance moyenne de `81,45 %` à **`85,25 %`** et réduit la part de mots sous 65 % de `14,83 %` à **`9,94 %`**.
- Les trois PDF officiels FILTISAC sont des **planches synthétiques d'une seule page réelle** (vérifié directement via PyMuPDF). L'aperçu 300 dpi du scan 2023 est archivé dans `data/processed/document_intelligence/visual_review/DOC-FILTISAC_CI-FY2023-1DE181E5_p001.png`.

## 6. Segmentation documentaire et enrichissement (Phase 4.2)

Le module `document_intelligence` inclut désormais la couche de segmentation structurelle (`chunk_models.py`, `chunker.py`, `chunk_validator.py`) documentée en détail dans [document-chunking.md](document-chunking.md) :
- **25 chunks structurels** produits sur le corpus FILTISAC CI (`7` en 2022, `7` en 2023 avec `needs_human_review=true`, `11` en 2024 après désentrelacement spatial vérifié de la mise en page paysage bi-colonne).
- **Conservation exacte à 100,00 %** des mots et caractères non-espaces sur les 3 PDF (`625/625`, `503/503`, `810/810` mots).
- **Liaison par provenance exacte** des 19 chunks `financial_table` vers les **374 / 374 observations** de `filtisac_financial_data_clean.csv` (`authoritative_for_calculations = false` : le moteur déterministe reste l'unique référence de calcul).
- Sorties : `data/processed/document_intelligence/document_chunks.jsonl`, `CHUNK_QUALITY_REPORT.csv`, `DOCUMENT_CHUNKING_REPORT.md`.

## 7. Recherche documentaire à double index et évaluation (Phase 4.3)

La couche de recherche lexicale déterministe (`retrieval_models.py`, `retriever.py`, `retrieval_evaluator.py`) est documentée dans [retrieval-evaluation.md](retrieval-evaluation.md) :
- **Double index strictement séparé :** index primaire (`primary_document`, 25 chunks PDF) et index analytique (`analytical_finding`, 12 anomalies `A001`–`A012` + 4 investigations `ISSUE-*` Phase 2.1).
- **Évaluation sur 36 questions de référence** (`data/reference/retrieval/filtisac_retrieval_benchmark.json`) à travers 7 variantes (`V0a` à `V5`) : `V4_bm25_metadata_aware` atteint `P@1 = 0.9355`, `MRR = 0.9677`, `Grade2_Recall@5 = 0.9892` et `5/5` d'abstention sur l'index primaire (`MRR = 0.8600` sur l'index analytique), confirmant qu'aucune base vectorielle n'est justifiée sur le corpus actuel.
- Sorties : `data/processed/document_intelligence/RETRIEVAL_EVALUATION_REPORT.md`, `retrieval_evaluation_results.csv`.
