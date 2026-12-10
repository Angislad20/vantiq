# VANTIQ — Phase 4.2 : Documentation Technique — Segmentation Documentaire & Enrichissement

## 1. Objectif et positionnement dans l'architecture

La Phase 4.2 transforme les pages extraites en Phase 4.1.1 (`data/processed/document_intelligence/extracted_pages.jsonl`) en **unités documentaires structurelles (`DocumentChunk`)** cohérentes, traçables et vérifiables, prêtes à alimenter un futur moteur de recherche et de citation (RAG).

Conformément à l'organisation rationalisée du dépôt (Phase 4.1.2) :
- **Code source :**
  - `document_intelligence/chunk_models.py`
  - `document_intelligence/chunker.py`
  - `document_intelligence/chunk_validator.py`
  - `document_intelligence/tests/test_chunking.py`
- **Livrables générés (`data/processed/document_intelligence/`) :**
  - `document_chunks.jsonl`
  - `CHUNK_QUALITY_REPORT.csv`
  - `DOCUMENT_CHUNKING_REPORT.md`
- **Documentation :**
  - `docs/document-chunking.md` (ce document) et mise à jour de `docs/document-intelligence.md`.

Aucune technologie externe, base vectorielle, couche d'embeddings, RAG, chatbot ou interface n'a été ajoutée. Aucun livrable des Phases 1 à 4.1.1 n'a été modifié.

---

## 2. Résultats de l'audit préalable des 3 documents FILTISAC CI

L'inspection ligne à ligne de `extracted_pages.jsonl` et des coordonnées spatiales PyMuPDF a mis en évidence **trois structures réelles distinctes** interdisant tout découpage uniforme :

| Document | Format & orientation | Extraction | Structure interne réelle | Particularités critiques |
| --- | --- | --- | --- | --- |
| **FY2022** (`DOC-FILTISAC_CI-FY2022-F3828776`) | Portrait A4 (`595 × 842 pt`), 1 page | `pymupdf_native` | Flux vertical unique : en-tête légal + 5 sections numérotées (`1-` à `5-`) + attestation CAC | Tableaux 2, 3, 4 en double panneau côte à côte (Actif/Passif, Charges/Produits, TFT). Tableau 5 sans unité imprimée (`A008`). |
| **FY2023** (`DOC-FILTISAC_CI-FY2023-1DE181E5`) | Scan portrait, 1 page | `ocr_tesseract` (`fra`, 300 dpi) | Flux vertical unique : en-tête OCR + 5 sections (`1-` à `5-`) + attestation CAC | Séparateurs `\|` produits par l'OCR ; bruit OCR localisé sur sections 1 (`enkfa`), 3 (`srrr 9077...`, ligne 35 sans libellé) et 4 (`flucde Trefo...`). Tableau 5 sans unité imprimée (`A009`). |
| **FY2024** (`DOC-FILTISAC_CI-FY2024-AC9B3CF0`) | **Paysage A4 (`842 × 595 pt`)**, 1 page | `pymupdf_native` | **Mise en page journal à 2 colonnes** séparées par une gouttière verticale vide (`x ∈ [407.6, 417.4]`) | Colonne gauche : en-tête, `1-`, `2-`, `4-`, `5-` (+ sous-tableau capitaux propres), `7-` (+ note dividende/action), attestation CAC. Colonne droite : `3-`, `6-` (+ sous-tableau capitaux propres). L'ordre `sort=True` pleine largeur entrelace gauche et droite sur les mêmes lignes. |

---

## 3. Stratégie de segmentation structurelle (`chunker.py`)

### 3.1 Désentrelacement spatial vérifié des pages natives multi-colonnes
Sur une page `pymupdf_native`, `_extract_layout_streams()` projette les boîtes englobantes des mots sur l'axe horizontal `X`. Un découpage en deux colonnes (`layout_mode = "two_column_deinterleaved"`) n'est activé que si **trois conditions cumulatives** sont réunies :
1. Il existe une gouttière centrale (`x ∈ [0.35 W, 0.65 W]`, largeur `>= 6 pt`) traversée par **aucun mot** sur toute la hauteur de la page ;
2. Chaque colonne contient au moins un **vrai titre de section indépendant** (ce qui empêche tout faux positif sur un bilan mono-colonne `ACTIF | PASSIF` comme FY2022) ;
3. Le multi-ensemble des tokens extraits des deux colonnes est **mathématiquement égal à 100 %** (`Counter`) à celui de `PageRecord.normalized_text` issu de la Phase 4.1.1.

### 3.2 Hiérarchie des unités documentaires
Au sein de chaque flux ordonné, le segmenteur isole dans l'ordre :
1. **`document_header` :** bloc d'identification légale et titre du document en tête de page 1 (avec détection de l'unité monétaire déclarée dans la bannière, ex. `kFCFA`).
2. **Sections (`section_title`) :** intitulés numérotés (`1- ...` à `7- ...`, chiffres romains, `NOTE`, `ANNEXE`, `CHAPITRE`, titres Markdown `#`/`##`).
3. **Sous-sections (`subsection_title`) :** sous-titres hiérarchiques (`1.1 ...`, `### ...`) ou sous-tableaux titrés sans chiffres précédés d'une ligne vide et immédiatement suivis d'une bannière d'unité/colonnes (ex. `Répartition des fonds propres après affectation du résultat` suivi de `(FCFA)` en FY2024).
4. **Tableaux financiers (`financial_table`) :** conservés **atomiques** jusqu'à `max_table_chars` (défaut `8 000` caractères). Si un tableau hors norme dépasse ce plafond, il n'est coupé qu'aux frontières de lignes en répétant l'en-tête de section, d'unité et de colonnes (`is_continuation = true`).
5. **Paragraphes narratifs (`narrative_text`) :** regroupés le long des frontières de paragraphes/phrases selon `target_text_chars` (`1 200` car.) et `max_text_chars` (`2 000` car.).
6. **Pieds de certification (`certification_footer`) :** formules légales d'attestation des Commissaires aux comptes isolées du dernier tableau financier.

---

## 4. Traitement des tableaux et gouvernance de calcul

Chaque chunk `financial_table` embarque un objet `table_structure` contenant :
- `table_title`, `column_headers`, `row_labels`, `fiscal_years_detected` ;
- `unit_detected` et `unit_status` (`printed_in_table`, `inherited_from_document_header`, ou `unconfirmed_in_table` — préservant l'absence d'arbitrage sur les affectations 2022 et 2023) ;
- `parsed_rows` (`row_label`, `values`, `raw_line`) : **aucune cellule vide (`[]`) ni aucun tiret (`["-"]`) n'est remplacé par zéro** ;
- `associated_notes` (ex. `Soit un dividende brut unitaire de 2000,67 Fcfa` rattaché à `7- Distributions`) ;
- `structuring_status` :
  - `structured` : tableau mono-panneau propre (9 tableaux sur FILTISAC) ;
  - `partially_structured_side_by_side` : tableau SYSCOHADA bi-panneau côte à côte (7 tableaux : Bilans 22/23/24, Comptes de résultat 22/24, TFT 22/24) ;
  - `textual_only_unreliable_structure` : tableau OCR présentant des lignes dégradées conservé tel quel en texte sans reconstitution inventée (3 tableaux du scan 2023 : CA, Compte de résultat, TFT) ;
- `authoritative_for_calculations = false` : **les chunks ne doivent jamais servir de source de calcul financier** ; `filtisac_financial_data_clean.csv` et `financial_engine/` demeurent l'unique référence déterministe.

---

## 5. Schéma des métadonnées et liaison aux données financières

Chaque enregistrement de `document_chunks.jsonl` expose les **20 champs obligatoires** (`chunk_id`, `document_id`, `entity_id`, `entity_name`, `fiscal_year`, `document_type`, `source_file`, `page_number` 1-indexé, `section_title`, `subsection_title`, `content_type`, `extraction_method`, `extraction_quality`, `needs_human_review`, `raw_text_hash`, `chunk_text`, `chunk_hash`, `chunk_index`, `total_chunks`, `created_at`) ainsi que les champs d'audit (`normalized_page_hash`, `char_count`, `word_count`, `line_count`, `layout_mode`, `layout_column`, `visual_render_path`, `page_store_path`, `table_structure`, `structured_data_link`, `warnings`).

### Règle stricte de liaison vers `filtisac_financial_data_clean.csv`
`structured_data_link` établit une liaison **exclusivement** lorsque le quadruplet de provenance `(entity_id, source_file == source_document_id, page_number, canonical_heading_key(section_or_subsection))` concorde exactement (`link_basis = "exact_provenance_section_match"`). **Aucune comparaison approximative de montants n'est utilisée.** Sur le corpus FILTISAC CI, les 19 chunks `financial_table` relient exactement **374 / 374 observations** (`OBS-0001` à `OBS-0374`).

---

## 6. Contrôles qualité, reconstruction et limites restantes

Le module `chunk_validator.py` vérifie systématiquement :
1. Absence de chunks vides (`empty_chunk`) ;
2. Unicité globale des `chunk_id` (`non_unique_chunk_id`) ;
3. Présence et cohérence des 20 métadonnées et des empreintes SHA-256 (`missing_or_invalid_metadata`) ;
4. Distinction entre doublons intra-document (`duplicate_chunk_intra_document`, erreur) et formules statutaires identiques inter-exercices (`duplicate_chunk_inter_document_boilerplate`, info) ;
5. Cohérence entre `total_chunks`, `chunk_index` (`0 .. total_chunks - 1`) et nombre réel de chunks produits (`chunk_count_consistency`) ;
6. Représentation de toutes les pages non vides (`unrepresented_page`) ;
7. Détection des tableaux fragmentés sans contexte ou totaux orphelins (`fragmented_table`) ;
8. **Reconstruction mathématique page par page (`reconstruct_and_compare_page`) :** comparaison exacte du multi-ensemble des mots et caractères non-espaces entre `PageRecord.normalized_text` et les chunks de la page (`100,00 %` sur les 3 PDF : `625/625`, `503/503`, `810/810` mots).

### Limites restantes documentées avant Phase 4.3
- Les artefacts OCR du scan 2023 (`<'<'È FILTIMAC`, `enkfa`, `srrr 9077 s750068 —--`, `flucde Trefo...`) sont volontairement préservés sans réécriture dans `chunk_text` ; tous les chunks 2023 portent `needs_human_review = true` et pointent vers `visual_render_path`.
- Les tableaux SYSCOHADA bi-panneaux conservent deux rubriques comptables sur une même ligne texte ; toute requête numérique dans un futur RAG devra interroger `financial_engine/` via `structured_data_link` plutôt que parser `chunk_text` à la volée.

## 7. Reproduction

```bash
.venv/bin/python -m document_intelligence.chunker --timestamp 2026-12-09T17:15:00Z
.venv/bin/pytest -v document_intelligence/tests tests financial_engine/tests
```
