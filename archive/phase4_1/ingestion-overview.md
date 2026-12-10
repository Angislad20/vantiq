# VANTIQ — Phase 4.1 / 4.1.1 : Documentation de l'architecture d'inventaire et d'ingestion documentaire

## 1. Objectif et périmètre

Le module `document_intelligence/` constitue la couche d'inventaire, d'extraction et de contrôle qualité documentaire de VANTIQ en amont de la future chaîne de découpage (Phase 4.2) et RAG.

- **Périmètre initial :** FILTISAC CI (`data/raw/filtisac/`, 3 PDF des exercices 2022, 2023 et 2024 — chacun vérifié à 1 page réelle directement depuis le PDF).
- **Extensibilité :** conçu pour accueillir plusieurs entreprises (`entity_id`), des PDF multi-pages et différents types documentaires (`financial_statements`, `annual_report`, `corporate_document`).
- **Hors périmètre :** aucun embedding, aucune base vectorielle, aucun RAG, aucun chatbot et aucun dashboard.

---

## 2. Architecture du module `document_intelligence/`

| Fichier | Responsabilité |
|---|---|
| `document_intelligence/models.py` | Dataclasses immuables `DocumentRecord` (couverture réelle `pdf_page_count`, `pages_processed`, `pages_with_text`, `pages_requiring_ocr`, `pages_failed`, `page_coverage_ratio` + métadonnées OCR), `PageRecord` (séparation stricte `raw_text` / `normalized_text`, signaux multi-critères, métriques OCR complètes), `ValidationIssue`. |
| `document_intelligence/extractor.py` | Extraction hybride par page : texte natif `pymupdf` (`sort=True`), évaluation multi-signaux (`assess_native_extraction`), bascule OCR Tesseract `fra` à `300 dpi` avec détection vérifiée de `fra.traineddata` et génération d'un rendu PNG pour contrôle visuel. |
| `document_intelligence/validator.py` | Contrôles qualité : couverture réelle (`pages_processed / pdf_page_count`), pages manquantes (`1..pdf_page_count`), statut `incomplete_coverage` bloquant toute validation partielle, distinction stricte doublons de fichiers (`duplicate_file_hash`) vs doublons de pages (`duplicate_page_text`), pages vides/en échec et qualité OCR. |
| `document_intelligence/inventory.py` | Découverte déterministe des PDF, SHA-256, persistance JSONL (`raw_text` + `normalized_text` séparés dans `data/processed/document_intelligence/extracted_pages.jsonl`) et export CSV/Markdown. |
| `document_intelligence/tests/test_document_intelligence.py` | Suite de 7 tests automatisés couvrant PDF multipages, tableau natif court, détection multi-signaux, séparation brut/normalisé, PDF corrompu/vide, couverture incomplète, distinction doublons fichier/page, OCR français `fra` et déterminisme. |

---

## 3. Règles clés (Phase 4.1.1)

1. **Couverture réelle des pages :** `page_coverage_ratio = pages_processed / pdf_page_count` (jamais calculé sur `pages_with_text`). Tout document ayant `pages_processed < pdf_page_count` ou `pages_failed > 0` passe en `incomplete_coverage` (jamais `ingested`).
2. **Détection OCR multi-signaux (`assess_native_extraction`) :** combine `char_count`, `image_coverage_ratio`, `abnormal_char_ratio` et `replacement_char_count` (`\ufffd`, `(cid:...)`). Une page native courte mais propre et sans image dominante (ex. petit tableau natif) reste en extraction native avec revue recommandée ; une page graphique (`img_cov >= 50 %` et `< 250` car.) ou contenant des caractères de remplacement déclenche l'OCR.
3. **Configuration OCR vérifiée (`fra`) :** utilise `fra` comme langue principale en vérifiant la présence effective de `fra.traineddata` (trouvé dans `/usr/share/tesseract-ocr/4.00/tessdata` pour Tesseract `5.3.4`). Ne prétend jamais utiliser une langue absente.
4. **Séparation `raw_text` / `normalized_text` :** `raw_text` conserve la sortie exacte de PyMuPDF ou Tesseract ; `normalized_text` applique une normalisation non destructive (Unicode NFC, fin de ligne `\n`, `\u00a0` → espace) stockée séparément avec son propre hash SHA-256.
5. **Revue humaine obligatoire sur OCR :** une confiance OCR élevée (`85,25 %` sur le scan 2023) n'est jamais assimilée à une validation humaine.

---

## 4. Exécution et tests

```bash
.venv/bin/python -m document_intelligence --timestamp 2026-12-09T13:25:00Z
.venv/bin/pytest -v document_intelligence/tests financial_engine_v3/tests financial_engine/tests tests
.venv/bin/ruff check document_intelligence financial_engine_v3 financial_engine tests scripts
.venv/bin/ruff format --check document_intelligence financial_engine_v3 financial_engine tests scripts
```
