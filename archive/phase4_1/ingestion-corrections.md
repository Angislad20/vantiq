# VANTIQ — Phase 4.1.1 : Rapport d'audit et de corrections de l'ingestion documentaire

**Périmètre :** revue corrective de `document_intelligence/` avant validation définitive de la Phase 4.1. Aucun livrable des Phases 1 à 3.2.1 ni aucune donnée financière source n'a été modifié (20/20 fichiers vérifiés par `sha256sum`).

---

## 1. Anomalies et faiblesses identifiées lors de l'audit Phase 4.1

1. **Champs de couverture de pages insuffisamment explicites :** `DOCUMENT_INVENTORY.csv` exposait `page_count` et `pages_processed`, mais ne distinguait pas `pdf_page_count`, `pages_with_text`, `pages_requiring_ocr`, `pages_failed` ni `page_coverage_ratio` (et ne disposait pas d'un statut dédié `incomplete_coverage`).
2. **Modèle OCR français `fra` non détecté :** en Phase 4.1, Tesseract `5.3.4` interrogeait uniquement `/usr/share/tesseract-ocr/5/tessdata/` (qui ne contenait que `eng` et `osd`), alors que `/usr/share/tesseract-ocr/4.00/tessdata/fra.traineddata` était déjà présent sur la machine. Le scan 2023 avait donc été traité en `eng` (`81,45 %` de confiance moyenne, `14,83 %` de mots sous `65 %`).
3. **Critère OCR mono-seuil :** la décision d'OCR reposait uniquement sur `len(native_text.strip()) < 50`, ce qui pouvait rater une page scannée portant un en-tête natif `>= 50` caractères ou déclencher inutilement l'OCR sur un petit tableau natif propre.
4. **Absence de séparation explicite `raw_text` / `normalized_text` :** seul `raw_text` était persisté, la normalisation ne servant qu'à calculer un hash temporaire.
5. **Métadonnées OCR incomplètes :** le moteur (`tesseract`), sa version (`5.3.4`), la configuration exacte (`--tessdata-dir ... --psm 6`), la résolution (`300 dpi`), le nombre de mots reconnus et la proportion de mots sous le seuil de confiance n'étaient pas enregistrés en colonnes dédiées.
6. **Risque de confusion entre doublon de fichier et doublon de page :** sur une copie exacte d'un fichier PDF, `duplicate_page_text` pouvait se déclencher en double sur un fichier déjà classé `duplicate_file_hash`.

---

## 2. Corrections apportées

1. **Vérification réelle du nombre de pages et métriques de couverture :**
   - Vérification directe par `pymupdf` et `pdfinfo` : les trois PDF FILTISAC CI contiennent bien **1 page réelle chacun** (`pdf_page_count = 1`, `pages_processed = 1`, `page_coverage_ratio = 1.0000`).
   - Ajout des 6 champs obligatoires (`pdf_page_count`, `pages_processed`, `pages_with_text`, `pages_requiring_ocr`, `pages_failed`, `page_coverage_ratio`) dans `DocumentRecord` et `DOCUMENT_INVENTORY.csv`, avec calcul strict de `page_coverage_ratio = pages_processed / pdf_page_count` et statut `incomplete_coverage` dès que `pages_processed < pdf_page_count` ou `pages_failed > 0`.
2. **Activation réelle de l'OCR français (`fra`) :**
   - `resolve_tesseract_language()` inspecte les répertoires tessdata système (`/usr/share/tesseract-ocr/5/tessdata`, `/usr/share/tesseract-ocr/4.00/tessdata`, etc.), détecte `/usr/share/tesseract-ocr/4.00/tessdata/fra.traineddata` et passe `--tessdata-dir /usr/share/tesseract-ocr/4.00/tessdata --psm 6` avec `lang="fra"`. Si le modèle demandé est absent, un fallback explicite est consigné sans jamais prétendre avoir utilisé la langue absente.
3. **Détection OCR multi-signaux (`assess_native_extraction`) :**
   - Combine `char_count`, `image_coverage_ratio`, `abnormal_char_ratio`, `replacement_char_count` (`\ufffd`, `(cid:...)`) et densité graphique.
   - Conserve en natif une page courte (`15 <= chars < 50`) sans image dominante (`img_cov < 25 %`) avec alerte de revue ; déclenche l'OCR si `replacement_char_count > 0`, `abnormal_char_ratio > 15 %`, ou `image_coverage_ratio >= 50 %` avec `< 250` caractères.
4. **Séparation non destructive `raw_text` / `normalized_text` :**
   - `extracted_pages.jsonl` stocke désormais côte à côte `raw_text` (brut intact) et `normalized_text` (Unicode NFC, `\r\n` → `\n`, `\u00a0` → espace), avec leurs empreintes respectives `raw_text_hash` et `normalized_text_hash` dans `PAGE_EXTRACTION_QUALITY.csv`.
5. **Traçabilité OCR complète :**
   - Enregistrement de `ocr_engine`, `ocr_engine_version`, `ocr_requested_language`, `ocr_language`, `ocr_config`, `ocr_dpi`, `ocr_mean_confidence`, `ocr_word_count` et `ocr_low_conf_word_ratio`, assortis d'un avertissement explicite indiquant qu'une confiance OCR élevée ne constitue jamais une validation humaine.
6. **Tests automatisés enrichis :** 7 tests dédiés dans [test_document_intelligence.py](../../document_intelligence/tests/test_document_intelligence.py) couvrant PDF multipages, tableau natif court, détection multi-signaux, séparation brut/normalisé, PDF corrompu/page vide, couverture incomplète, distinction doublon fichier vs doublon page et OCR français `fra`.

---

## 3. Comparaison Avant / Après sur le corpus FILTISAC CI

| Métrique (Scan 2023 — `DOC-FILTISAC_CI-FY2023-1DE181E5`, p. 1) | Avant (Phase 4.1) | Après (Phase 4.1.1) | Évolution |
|---|---:|---:|---|
| Pages PDF réelles / traitées / couverture | `1` / `1` / *(non exposé)* | `1` / `1` / **`100,00 %`** (`1.0000`) | Traçabilité complète |
| Langue OCR utilisée | `eng` (fallback) | **`fra`** (vérifié dans `4.00/tessdata`) | Modèle français activé |
| Moteur & version enregistrés | *(absent)* | **`tesseract 5.3.4`** (`300 dpi`, `--psm 6`) | Traçabilité complète |
| Confiance OCR moyenne | `81,45 %` | **`85,25 %`** | **`+3,80 pts`** |
| Mots reconnus / sous seuil `65 %` | `526` / `78` (`14,83 %`) | `503` / **`50` (`9,94 %`)** | **`-4,89 pts`** de mots douteux |
| Chiffres reconnus | `798` | **`805`** | `+7` chiffres |
| `raw_text` et `normalized_text` séparés | Non | **Oui** (`raw_text_hash` + `normalized_text_hash`) | Non destructif |
| Statut documentaire & revue humaine | `needs_human_review` (`true`) | `needs_human_review` (`true`) | Inchangé (prudence maintenue) |

Les deux PDF natifs (`2022` : `8 147` car., `img_cov=0,20 %` ; `2024` : `11 666` car., `img_cov=0,14 %`) restent à `100 %` de couverture, `pymupdf_native`, `high`, `ingested`.

---

## 4. Points non résolus / limites subsistantes

- **Modèle `fra.traineddata` issu de `tesseract-ocr/4.00/tessdata` :** pleinement compatible avec Tesseract `5.3.4`, mais l'installation future d'un modèle `fra` plus récent (`tessdata_best` 5.x) dans `/usr/share/tesseract-ocr/5/tessdata/` pourrait encore améliorer la précision sur les tableaux scannés.
- **Revue humaine indispensable sur le scan 2023 :** malgré le passage à `85,25 %` en français, `50/503` mots (`9,94 %`) restent sous `65 %` de confiance ; le rendu visuel 300 dpi (`DOC-FILTISAC_CI-FY2023-1DE181E5_p001.png`) demeure requis pour tout contrôle chiffré.
- **Tableaux juxtaposés multi-colonnes :** la lecture linéaire du texte brut convient au futur découpage documentaire (Phase 4.2), mais ne remplace pas les tables structurées validées (Phases 1–3.2.1) pour les calculs financiers.
