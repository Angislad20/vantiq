"""Tests unitaires, de reconstruction et d'intégration de bout en bout — Phase 4.2 (Chunking)."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pandas as pd

from document_intelligence.chunk_models import (
    CONTENT_DOCUMENT_HEADER,
    CONTENT_FINANCIAL_TABLE,
    CONTENT_NARRATIVE_TEXT,
    LAYOUT_TWO_COLUMN,
    TABLE_STATUS_SIDE_BY_SIDE,
    TABLE_STATUS_STRUCTURED,
    TABLE_STATUS_TEXTUAL_ONLY,
    UNIT_STATUS_PRINTED_IN_TABLE,
    UNIT_STATUS_UNCONFIRMED,
    ChunkingConfig,
)
from document_intelligence.chunk_validator import validate_chunks_batch
from document_intelligence.chunker import (
    chunk_document_pages,
    load_ingested_corpus,
    run_chunking_pipeline,
)
from document_intelligence.extractor import compute_sha256_text, normalize_text_non_destructive
from document_intelligence.models import (
    METHOD_EMPTY,
    METHOD_OCR,
    METHOD_PYMUPDF,
    QUALITY_EMPTY,
    QUALITY_HIGH,
    QUALITY_MEDIUM,
    STATUS_INGESTED,
    DocumentRecord,
    PageRecord,
)

ROOT = Path(__file__).resolve().parents[2]
DI_DIR = ROOT / "data" / "processed" / "document_intelligence"
INVENTORY_CSV = DI_DIR / "DOCUMENT_INVENTORY.csv"
PAGES_JSONL = DI_DIR / "extracted_pages.jsonl"
CLEAN_FIN_CSV = ROOT / "data" / "processed" / "validation" / "filtisac_financial_data_clean.csv"

REQUIRED_CHUNK_KEYS = {
    "chunk_id",
    "document_id",
    "entity_id",
    "entity_name",
    "fiscal_year",
    "document_type",
    "source_file",
    "page_number",
    "section_title",
    "subsection_title",
    "content_type",
    "extraction_method",
    "extraction_quality",
    "needs_human_review",
    "raw_text_hash",
    "chunk_text",
    "chunk_hash",
    "chunk_index",
    "total_chunks",
    "created_at",
}


def _make_doc(
    doc_id: str = "DOC-TEST_CO-FY2024-AABBCCDD",
    *,
    entity_id: str = "TEST_CO",
    fiscal_year: int | None = 2024,
    source_file: str = "data/raw/test/report_2024.pdf",
    page_count: int = 1,
) -> DocumentRecord:
    return DocumentRecord(
        document_id=doc_id,
        entity_id=entity_id,
        entity_name="Test Corp S.A.",
        fiscal_year=fiscal_year,
        document_type="annual_report",
        document_title="Rapport annuel 2024 — Test Corp S.A.",
        publication_date="2025-04-15",
        source_file=source_file,
        file_hash="aabbccdd" * 8,
        file_size_bytes=12345,
        pdf_page_count=page_count,
        pages_processed=page_count,
        pages_with_text=page_count,
        pages_requiring_ocr=0,
        pages_failed=0,
        page_coverage_ratio=1.0,
        extraction_method=METHOD_PYMUPDF,
        ocr_engine="",
        ocr_engine_version="",
        ocr_language="",
        ocr_config="",
        document_status=STATUS_INGESTED,
        ingestion_timestamp="2026-12-09T12:00:00Z",
        pdf_creator="",
        pdf_producer="",
        pdf_creation_date="",
        warnings=(),
    )


def _make_page(
    raw_text: str,
    *,
    doc_id: str = "DOC-TEST_CO-FY2024-AABBCCDD",
    source_file: str = "data/raw/test/report_2024.pdf",
    page_number: int = 1,
    method: str = METHOD_PYMUPDF,
    quality: str = QUALITY_HIGH,
    needs_review: bool = False,
) -> PageRecord:
    norm = normalize_text_non_destructive(raw_text)
    stripped = raw_text.strip()
    words = stripped.split() if stripped else []
    return PageRecord(
        document_id=doc_id,
        source_file=source_file,
        page_number=page_number,
        raw_text=raw_text,
        normalized_text=norm,
        extraction_method=method,
        extraction_quality=quality,
        char_count=len(stripped),
        word_count=len(words),
        digit_count=sum(c.isdigit() for c in stripped),
        line_count=len([ln for ln in raw_text.splitlines() if ln.strip()]),
        raw_text_hash=compute_sha256_text(raw_text),
        normalized_text_hash=compute_sha256_text(norm),
        image_coverage_ratio=0.0,
        abnormal_char_ratio=0.0,
        replacement_char_count=0,
        ocr_trigger_signals=(),
        ocr_engine="tesseract" if method == METHOD_OCR else "",
        ocr_engine_version="5.3.4" if method == METHOD_OCR else "",
        ocr_requested_language="fra" if method == METHOD_OCR else "",
        ocr_language="fra" if method == METHOD_OCR else "",
        ocr_config="--psm 6" if method == METHOD_OCR else "",
        ocr_dpi=300 if method == METHOD_OCR else None,
        ocr_mean_confidence=84.0 if method == METHOD_OCR else None,
        ocr_word_count=len(words) if method == METHOD_OCR else None,
        ocr_low_conf_word_ratio=0.08 if method == METHOD_OCR else None,
        visual_render_path="",
        needs_human_review=needs_review,
        warnings=(),
    )


def test_structural_chunking_multipage_narrative_tables_and_empty_page():
    """Vérifie le découpage structurel multi-pages (paragraphes configurables + tableaux intacts + page vide)."""
    doc = _make_doc(page_count=3)
    para_a = (
        "Au cours de l'exercice 2024, la société a poursuivi la modernisation industrielle de ses lignes "
        "d'extrusion et de tissage afin de sécuriser ses délais d'approvisionnement régionaux."
    )
    para_b = (
        "Les tensions logistiques observées au premier semestre ont pesé sur les volumes livrés, mais la "
        "discipline stricte de gestion des stocks a limité l'immobilisation de trésorerie opérationnelle."
    )
    para_c = (
        "La direction générale rappelle que l'ensemble des investissements engagés respecte les critères "
        "internes de rentabilité économique définis par le conseil d'administration."
    )
    page1_txt = (
        "Société Anonyme au capital de 1 000 000 000 FCFA\n"
        "ETATS FINANCIERS AU 31/12/2024 (en milliers de FCFA)\n\n"
        "1- RAPPORT D'ACTIVITE\n\n"
        "1.1 Evolution commerciale\n\n"
        f"{para_a}\n\n{para_b}\n\n{para_c}"
    )
    table_txt = (
        "2- SYNTHESE DES PERFORMANCES\n\n"
        "                                    Exercice 2024       Exercice 2023\n"
        "Chiffre d'affaires                     12 500 000          11 200 000\n"
        "Subvention d'exploitation\n"
        "Dividendes proposés                             -             400 000\n"
        "Résultat net                            1 450 000           1 120 000"
    )
    p1 = _make_page(page1_txt, page_number=1)
    p2 = _make_page(table_txt, page_number=2)
    p3 = _make_page("   \n  ", page_number=3, method=METHOD_EMPTY, quality=QUALITY_EMPTY, needs_review=True)

    # Limite narrative basse (260 car.) pour forcer la segmentation propre des paragraphes,
    # sans jamais découper le tableau financier de la page 2 (> 300 car.) !
    cfg = ChunkingConfig(
        target_text_chars=260,
        max_text_chars=400,
        max_table_chars=4000,
        enable_pdf_column_deinterleaving=False,
    )
    chunks, layouts = chunk_document_pages([doc], [p1, p2, p3], config=cfg, created_at="2026-12-09T12:00:00Z")
    recs, issues = validate_chunks_batch([doc], [p1, p2, p3], chunks, page_layout_modes=layouts)

    assert [i for i in issues if i.severity == "error"] == []
    assert all(r.is_exact_token_conservation for r in recs)
    assert recs[2].chunk_count == 0  # page 3 vide : aucun chunk inventé

    # Page 1 : un en-tête et plusieurs segments narratifs sous « 1- RAPPORT D'ACTIVITE / 1.1 Evolution commerciale ».
    p1_chunks = [c for c in chunks if c.page_number == 1]
    assert p1_chunks[0].content_type == CONTENT_DOCUMENT_HEADER
    nar_chunks = [c for c in p1_chunks if c.content_type == CONTENT_NARRATIVE_TEXT]
    assert len(nar_chunks) >= 2
    assert all(c.section_title == "1- RAPPORT D'ACTIVITE" for c in nar_chunks)
    assert all(c.subsection_title == "1.1 Evolution commerciale" for c in nar_chunks)

    # Page 2 : un segment `financial_table` intact ; cellule vide et tiret préservés sans les convertir en zéro.
    p2_chunks = [c for c in chunks if c.page_number == 2]
    assert len(p2_chunks) == 1
    tbl_chunk = p2_chunks[0]
    assert tbl_chunk.content_type == CONTENT_FINANCIAL_TABLE
    assert tbl_chunk.table_structure is not None
    assert tbl_chunk.table_structure.structuring_status == TABLE_STATUS_STRUCTURED
    assert tbl_chunk.table_structure.fiscal_years_detected == (2024, 2023)
    rows_by_lbl = {r.row_label: r.values for r in tbl_chunk.table_structure.parsed_rows}
    assert rows_by_lbl["Subvention d'exploitation"] == ()
    assert rows_by_lbl["Dividendes proposés"] == ("-", "400 000")


def test_oversized_table_preserves_header_context_and_ocr_degradation_flagged():
    """Vérifie la répétition d'en-tête sur tableau hors norme et le marquage honnête d'un tableau OCR dégradé."""
    doc = _make_doc(page_count=2)
    big_rows = "\n".join(f"Rubrique analytique {idx:02d}                     {1000 + idx} 000" for idx in range(1, 16))
    p1 = _make_page(
        f"1- DETAIL ANALYTIQUE\n(FCFA)\n{big_rows}",
        page_number=1,
    )
    p2 = _make_page(
        "2- COMPTE DE RESULTAT\n"
        "Exercice 2023 Exercice 2022\n"
        "srrr 9077 s750068 —--\n"
        "1832610 582 865\n"
        "Résultat Net 3075 971 153 483",
        page_number=2,
        method=METHOD_OCR,
        quality=QUALITY_MEDIUM,
        needs_review=True,
    )

    cfg = ChunkingConfig(max_table_chars=320, enable_pdf_column_deinterleaving=False)
    chunks, layouts = chunk_document_pages([doc], [p1, p2], config=cfg, created_at="2026-12-09T12:00:00Z")
    recs, issues = validate_chunks_batch([doc], [p1, p2], chunks, page_layout_modes=layouts)

    assert [i for i in issues if i.severity == "error"] == []
    p1_tables = [c for c in chunks if c.page_number == 1]
    assert len(p1_tables) >= 2
    assert p1_tables[0].table_structure is not None and not p1_tables[0].table_structure.is_continuation
    for cont in p1_tables[1:]:
        assert cont.table_structure is not None
        assert cont.table_structure.is_continuation is True
        assert "(FCFA)" in cont.chunk_text
        assert cont.table_structure.unit_detected == "FCFA"
        assert cont.table_structure.unit_status == UNIT_STATUS_PRINTED_IN_TABLE
    assert "répétition volontaire d'en-tête" in recs[0].segmentation_differences_note

    ocr_chunk = next(c for c in chunks if c.page_number == 2)
    assert ocr_chunk.needs_human_review is True
    assert ocr_chunk.table_structure is not None
    assert ocr_chunk.table_structure.structuring_status == TABLE_STATUS_TEXTUAL_ONLY
    assert ocr_chunk.table_structure.authoritative_for_calculations is False


def test_validator_catches_all_eight_error_conditions():
    """Vérifie explicitement les 8 familles de contrôles d'intégrité de `chunk_validator`."""
    doc = _make_doc(page_count=2)
    p1 = _make_page("1- SECTION A\n\nExercice 2024\nPoste alpha          10 000", page_number=1)
    p2 = _make_page("2- SECTION B\n\nParagraphe important qui doit être représenté dans les chunks.", page_number=2)

    chunks, _ = chunk_document_pages([doc], [p1, p2], created_at="2026-12-09T12:00:00Z")
    c0 = chunks[0]

    # Construire un lot volontairement défectueux couvrant tous les cas d'erreur :
    # ID dupliqué, doublon dans le document, segment vide et perte de texte en page 1.
    # La page 2 manque et le tableau est fragmenté (« TOTAL ACTIF » dans le texte narratif).
    # + 7) métadonnées manquantes + 8) total_chunks incohérent
    corrupted_text = "1- SECTION A\n\nExercice 2024\nPoste"  # perte de "alpha 10 000"
    bad_loss = replace(c0, chunk_text=corrupted_text, chunk_hash=compute_sha256_text(corrupted_text), total_chunks=99)
    bad_dup_id_and_hash = replace(bad_loss)  # même chunk_id ET même chunk_hash intra-doc
    bad_empty = replace(
        c0,
        chunk_id="CHK-EMPTY",
        chunk_text="   ",
        chunk_hash="",
        char_count=0,
        section_title="",
        chunk_index=2,
    )
    frag_txt = "Commentaire isolé contenant TOTAL ACTIF 50 000 000 arraché du bilan."
    bad_frag = replace(
        c0,
        chunk_id="CHK-FRAG",
        content_type=CONTENT_NARRATIVE_TEXT,
        table_structure=None,
        chunk_text=frag_txt,
        chunk_hash=compute_sha256_text(frag_txt),
        chunk_index=3,
    )

    _, issues = validate_chunks_batch([doc], [p1, p2], [bad_loss, bad_dup_id_and_hash, bad_empty, bad_frag])
    triggered = {i.check_name for i in issues if i.severity == "error"}

    assert "non_unique_chunk_id" in triggered
    assert "duplicate_chunk_intra_document" in triggered
    assert "empty_chunk" in triggered
    assert "missing_or_invalid_metadata" in triggered
    assert "chunk_count_consistency" in triggered
    assert "unrepresented_page" in triggered
    assert "fragmented_table" in triggered
    assert "text_loss" in triggered


def test_structured_link_is_strictly_provenance_based_never_fuzzy_amounts():
    """Prouve qu'aucun lien n'est créé sur simple ressemblance numérique si la provenance diffère."""
    doc = _make_doc(
        entity_id="FILTISAC_CI",
        fiscal_year=2024,
        source_file="data/raw/other_doc_not_in_clean_csv.pdf",
    )
    # Ce texte reprend exactement les chiffres du CA 2024 de FILTISAC, mais provient d'un autre fichier source !
    p1 = _make_page(
        "1- CHIFFRE D'AFFAIRES ANNUEL\n"
        "Exercice 2024     Exercice 2023\n"
        "Chiffre d'affaires     30 694 517     38 214 973",
        doc_id=doc.document_id,
        source_file=doc.source_file,
        page_number=1,
    )
    clean_df = pd.read_csv(CLEAN_FIN_CSV, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    chunks, _ = chunk_document_pages([doc], [p1], structured_financial_df=clean_df, created_at="2026-12-09T12:00:00Z")
    assert len(chunks) == 1
    assert chunks[0].structured_data_link.is_linked is False
    assert chunks[0].structured_data_link.observation_count == 0


def test_filtisac_corpus_end_to_end_determinism_provenance_and_374_observations(tmp_path: Path):
    """Vérifie le pipeline complet Phase 4.2 sur les 3 PDF FILTISAC CI (2022, 2023, 2024)."""
    dir1 = tmp_path / "run1"
    dir2 = tmp_path / "run2"
    dir1.mkdir()
    dir2.mkdir()
    out_jsonl_1 = dir1 / "document_chunks.jsonl"
    out_csv_1 = dir1 / "CHUNK_QUALITY_REPORT.csv"
    out_md_1 = dir1 / "DOCUMENT_CHUNKING_REPORT.md"

    out_jsonl_2 = dir2 / "document_chunks.jsonl"
    out_csv_2 = dir2 / "CHUNK_QUALITY_REPORT.csv"
    out_md_2 = dir2 / "DOCUMENT_CHUNKING_REPORT.md"

    fixed_ts = "2026-12-09T17:15:00Z"
    chunks1, recs1, issues1 = run_chunking_pipeline(
        inventory_csv_path=INVENTORY_CSV,
        pages_jsonl_path=PAGES_JSONL,
        workspace_root=ROOT,
        clean_financial_csv_path=CLEAN_FIN_CSV,
        output_chunks_jsonl_path=out_jsonl_1,
        chunk_quality_csv_path=out_csv_1,
        chunking_report_md_path=out_md_1,
        created_at=fixed_ts,
    )
    run_chunking_pipeline(
        inventory_csv_path=INVENTORY_CSV,
        pages_jsonl_path=PAGES_JSONL,
        workspace_root=ROOT,
        clean_financial_csv_path=CLEAN_FIN_CSV,
        output_chunks_jsonl_path=out_jsonl_2,
        chunk_quality_csv_path=out_csv_2,
        chunking_report_md_path=out_md_2,
        created_at=fixed_ts,
    )

    # 1. Déterminisme strict octet par octet
    assert out_jsonl_1.read_bytes() == out_jsonl_2.read_bytes()
    assert out_csv_1.read_bytes() == out_csv_2.read_bytes()
    assert out_md_1.read_bytes() == out_md_2.read_bytes()

    # 2. Zéro erreur, zéro perte de mots sur les 3 documents
    assert [i for i in issues1 if i.severity in ("error", "warning")] == []
    assert len(recs1) == 3
    assert all(r.is_exact_token_conservation for r in recs1)
    assert all(r.token_retention_ratio == 1.0 and r.char_retention_ratio == 1.0 for r in recs1)

    rec_by_fy = {r.document_id: r for r in recs1}
    assert rec_by_fy["DOC-FILTISAC_CI-FY2024-AC9B3CF0"].layout_mode == LAYOUT_TWO_COLUMN

    # 3. Présence des 20 métadonnées obligatoires et traçabilité complète vers extracted_pages.jsonl
    _, pages = load_ingested_corpus(INVENTORY_CSV, PAGES_JSONL)
    page_by_key = {(p.document_id, p.page_number): p for p in pages}

    jsonl_records = [json.loads(ln) for ln in out_jsonl_1.read_text(encoding="utf-8").splitlines()]
    assert len(jsonl_records) == len(chunks1) == 25
    for rec in jsonl_records:
        assert REQUIRED_CHUNK_KEYS <= set(rec.keys())
        assert rec["page_number"] >= 1
        assert (ROOT / str(rec["source_file"])).is_file()
        src_page = page_by_key[(str(rec["document_id"]), int(rec["page_number"]))]
        assert rec["raw_text_hash"] == src_page.raw_text_hash
        assert rec["needs_human_review"] == src_page.needs_human_review

    # 4. Vérification des statuts de tableaux et unités (affectations 2022/2023 non arbitrées vs 2024 en FCFA)
    approp_22 = next(c for c in chunks1 if c.fiscal_year == 2022 and "AFFECTATION" in c.section_title.upper())
    approp_23 = next(c for c in chunks1 if c.fiscal_year == 2023 and "AFFECTATION" in c.section_title.upper())
    approp_24 = next(
        c
        for c in chunks1
        if c.fiscal_year == 2024 and "affectation" in c.section_title.lower() and not c.subsection_title
    )
    bilan_24 = next(c for c in chunks1 if c.fiscal_year == 2024 and "BILAN" in c.section_title)
    is_23 = next(c for c in chunks1 if c.fiscal_year == 2023 and "COMPTE DE RESULTAT" in c.section_title)

    assert approp_22.table_structure is not None and approp_22.table_structure.unit_status == UNIT_STATUS_UNCONFIRMED
    assert approp_23.table_structure is not None and approp_23.table_structure.unit_status == UNIT_STATUS_UNCONFIRMED
    assert approp_24.table_structure is not None and approp_24.table_structure.unit_detected == "FCFA"
    assert (
        bilan_24.table_structure is not None
        and bilan_24.table_structure.structuring_status == TABLE_STATUS_SIDE_BY_SIDE
    )
    assert is_23.table_structure is not None and is_23.table_structure.structuring_status == TABLE_STATUS_TEXTUAL_ONLY
    assert is_23.needs_human_review is True

    # 5. Couverture exacte des 374 observations structurées sans doublon ni omission
    all_linked_obs = [oid for c in chunks1 for oid in c.structured_data_link.observation_ids]
    clean_df = pd.read_csv(CLEAN_FIN_CSV, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    expected_obs = list(clean_df["observation_id"])
    assert len(all_linked_obs) == 374
    assert set(all_linked_obs) == set(expected_obs)
