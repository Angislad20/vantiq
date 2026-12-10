"""Tests automatisés complets de l'ingestion documentaire (Phase 4.1.1)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pandas as pd
import pymupdf

from document_intelligence import (
    METHOD_OCR,
    METHOD_PYMUPDF,
    QUALITY_EMPTY,
    QUALITY_HIGH,
    QUALITY_MEDIUM,
    STATUS_DUPLICATE,
    STATUS_FAILED,
    STATUS_INCOMPLETE,
    STATUS_INGESTED,
    STATUS_NEEDS_REVIEW,
    DocumentRecord,
    PageRecord,
    ingest_directory,
    run_ingestion_pipeline,
    validate_ingestion_batch,
)
from document_intelligence.extractor import assess_native_extraction, normalize_text_non_destructive

ROOT = Path(__file__).resolve().parents[2]
FILTISAC_RAW_DIR = ROOT / "data" / "raw" / "filtisac"


def _create_native_pdf(path: Path, pages_text: list[str]) -> None:
    doc = pymupdf.open()
    for txt in pages_text:
        page = doc.new_page()
        if txt:
            page.insert_text((72, 72), txt, fontsize=12)
    doc.save(str(path))
    doc.close()


def test_multipage_pdf_full_coverage_and_original_pagination(tmp_path: Path):
    pdf = tmp_path / "20240501_etats_financiers_exercice_2024_multi.pdf"
    _create_native_pdf(
        pdf,
        [
            "PAGE 1 BILAN ACTIF EXERCICE 2024 TOTAL ACTIF 61 061 747 kFCFA FILTISAC",
            "PAGE 2 COMPTE DE RESULTAT EXERCICE 2024 CHIFFRE D AFFAIRES 30 694 517 kFCFA",
            "PAGE 3 TABLEAU DE FLUX DE TRESORERIE EXERCICE 2024 TRESORERIE 18 831 391 kFCFA",
        ],
    )
    docs, pages, issues = ingest_directory(
        tmp_path,
        workspace_root=tmp_path,
        entity_id="TEST_CO",
        entity_name="Test Corp",
        ingestion_timestamp="2026-01-01T00:00:00Z",
    )
    assert len(docs) == 1
    d = docs[0]
    assert d.pdf_page_count == 3
    assert d.pages_processed == 3
    assert d.pages_with_text == 3
    assert d.pages_requiring_ocr == 0
    assert d.pages_failed == 0
    assert d.page_coverage_ratio == 1.0
    assert d.document_status == STATUS_INGESTED
    assert [p.page_number for p in pages] == [1, 2, 3]
    assert all(p.extraction_quality == QUALITY_HIGH and not p.needs_human_review for p in pages)
    assert issues == []


def test_compact_native_table_page_stays_native_and_multisignal_ocr_triggers(tmp_path: Path):
    # Une page native courte, sans image dominante, conserve son tableau compact.
    compact_pdf = tmp_path / "20240501_compact_table.pdf"
    _create_native_pdf(compact_pdf, ["CA 2024: 30 694 517 kFCFA\nRN: 18 595"])
    docs, pages, _ = ingest_directory(tmp_path, workspace_root=tmp_path, ingestion_timestamp="2026-01-01T00:00:00Z")
    assert len(pages) == 1
    assert pages[0].extraction_method == METHOD_PYMUPDF
    assert pages[0].extraction_quality == QUALITY_MEDIUM
    assert pages[0].needs_human_review is True
    assert docs[0].pages_requiring_ocr == 0

    # La présence de caractères de remplacement impose l'OCR, même au-delà de 50 caractères.
    doc = pymupdf.open()
    pg = doc.new_page()
    garbled = "ETATS FINANCIERS 2024 " + ("\ufffd" * 5) + " MONTANTS EN KFCFA 12345678901234567890"
    assessment = assess_native_extraction(pg, garbled)
    doc.close()
    assert assessment.requires_ocr is True
    assert assessment.replacement_char_count == 5
    assert any("replacement_or_cid_chars" in s for s in assessment.trigger_signals)


def test_raw_and_normalized_text_separation():
    raw = "Résultat\u00a0net\r\n\r\n\r\n  18 595 275   \r\n"
    norm = normalize_text_non_destructive(raw)
    assert "\u00a0" in raw  # Le texte brut est préservé.
    assert "\u00a0" not in norm
    assert "\r" not in norm
    assert norm == "Résultat net\n\n  18 595 275"


def test_unreadable_pdf_and_empty_page(tmp_path: Path):
    bad_pdf = tmp_path / "20240101_corrupted.pdf"
    bad_pdf.write_bytes(b"NOT_A_VALID_PDF")

    blank_pdf = tmp_path / "20240102_blank.pdf"
    _create_native_pdf(blank_pdf, [""])

    docs, pages, issues = ingest_directory(
        tmp_path,
        workspace_root=tmp_path,
        visual_review_dir=tmp_path / "visual",
        ingestion_timestamp="2026-01-01T00:00:00Z",
    )
    by_name = {Path(d.source_file).name: d for d in docs}
    assert by_name["20240101_corrupted.pdf"].document_status == STATUS_FAILED
    assert by_name["20240101_corrupted.pdf"].pdf_page_count == 0
    assert by_name["20240101_corrupted.pdf"].page_coverage_ratio == 0.0

    blank_doc = by_name["20240102_blank.pdf"]
    assert blank_doc.pdf_page_count == 1
    assert blank_doc.pages_processed == 1
    assert blank_doc.pages_with_text == 0
    assert blank_doc.page_coverage_ratio == 1.0  # calculé sur pages_processed, pas pages_with_text
    assert blank_doc.document_status == STATUS_NEEDS_REVIEW
    blank_page = next(p for p in pages if p.document_id == blank_doc.document_id)
    assert blank_page.extraction_quality == QUALITY_EMPTY
    assert blank_page.raw_text.strip() == ""
    assert any(i.check_name == "empty_or_failed_page" for i in issues)


def test_distinction_between_file_duplicates_and_page_duplicates(tmp_path: Path):
    pdf1 = tmp_path / "20240501_doc_a.pdf"
    pdf2 = tmp_path / "20240502_doc_b_exact_copy.pdf"
    dup_pages_pdf = tmp_path / "20240503_dup_pages.pdf"

    _create_native_pdf(pdf1, ["ETATS FINANCIERS CERTIFIES PAR LES COMMISSAIRES AUX COMPTES 2024 TEST"])
    shutil.copyfile(pdf1, pdf2)
    same_text = "MEME CONTENU EXACT REPETE SUR DEUX PAGES CONSECUTIVES POUR TEST DE DUPLICATION 123456"
    _create_native_pdf(dup_pages_pdf, [same_text, same_text])

    docs, _, issues = ingest_directory(tmp_path, workspace_root=tmp_path, ingestion_timestamp="2026-01-01T00:00:00Z")
    by_name = {Path(d.source_file).name: d for d in docs}

    # pdf2 est un doublon de fichier -> duplicate_file_hash uniquement (pas duplicate_page_text)
    dup_file_doc = by_name["20240502_doc_b_exact_copy.pdf"]
    assert dup_file_doc.document_status == STATUS_DUPLICATE
    assert any(i.check_name == "duplicate_file_hash" and i.document_id == dup_file_doc.document_id for i in issues)
    assert not any(i.check_name == "duplicate_page_text" and i.document_id == dup_file_doc.document_id for i in issues)

    # dup_pages_pdf est un fichier distinct avec 2 pages identiques -> duplicate_page_text uniquement
    dup_page_doc = by_name["20240503_dup_pages.pdf"]
    assert dup_page_doc.document_status == STATUS_NEEDS_REVIEW
    assert any(i.check_name == "duplicate_page_text" and i.document_id == dup_page_doc.document_id for i in issues)
    assert not any(i.check_name == "duplicate_file_hash" and i.document_id == dup_page_doc.document_id for i in issues)


def test_incomplete_coverage_never_marked_ingested():
    doc = DocumentRecord(
        document_id="DOC-TEST-FY2024-12345678",
        entity_id="TEST",
        entity_name="Test",
        fiscal_year=2024,
        document_type="financial_statements",
        document_title="Test",
        publication_date="2024-05-01",
        source_file="test.pdf",
        file_hash="a" * 64,
        file_size_bytes=100,
        pdf_page_count=4,
        pages_processed=2,
        pages_with_text=2,
        pages_requiring_ocr=0,
        pages_failed=0,
        page_coverage_ratio=0.5,
        extraction_method=METHOD_PYMUPDF,
        ocr_engine="",
        ocr_engine_version="",
        ocr_language="",
        ocr_config="",
        document_status=STATUS_INGESTED,
        ingestion_timestamp="2026-01-01T00:00:00Z",
        pdf_creator="",
        pdf_producer="",
        pdf_creation_date="",
        warnings=(),
    )
    pages = [
        PageRecord(
            document_id=doc.document_id,
            source_file="test.pdf",
            page_number=n,
            raw_text=f"Contenu page {n}",
            normalized_text=f"Contenu page {n}",
            extraction_method=METHOD_PYMUPDF,
            extraction_quality=QUALITY_HIGH,
            char_count=14,
            word_count=3,
            digit_count=1,
            line_count=1,
            raw_text_hash=f"rh{n}",
            normalized_text_hash=f"nh{n}",
            image_coverage_ratio=0.0,
            abnormal_char_ratio=0.0,
            replacement_char_count=0,
            ocr_trigger_signals=(),
            ocr_engine="",
            ocr_engine_version="",
            ocr_requested_language="",
            ocr_language="",
            ocr_config="",
            ocr_dpi=None,
            ocr_mean_confidence=None,
            ocr_word_count=None,
            ocr_low_conf_word_ratio=None,
            visual_render_path="",
            needs_human_review=False,
            warnings=(),
        )
        for n in (1, 3)
    ]
    v_docs, _, issues = validate_ingestion_batch([doc], pages)
    assert v_docs[0].document_status == STATUS_INCOMPLETE
    assert v_docs[0].page_coverage_ratio == 0.5
    assert {"page_count_consistency", "missing_pages"} <= {i.check_name for i in issues}


def test_filtisac_french_ocr_and_end_to_end_determinism(tmp_path: Path):
    ts = "2026-12-09T13:25:00Z"
    inv1, pq1, rep1 = tmp_path / "inv1.csv", tmp_path / "pq1.csv", tmp_path / "rep1.md"
    jsonl_path = tmp_path / "extracted_pages.jsonl"
    vis_dir = tmp_path / "visual"

    docs, pages, _ = run_ingestion_pipeline(
        input_dir=FILTISAC_RAW_DIR,
        workspace_root=ROOT,
        inventory_csv_path=inv1,
        page_quality_csv_path=pq1,
        report_md_path=rep1,
        raw_text_jsonl_path=jsonl_path,
        visual_review_dir=vis_dir,
        ingestion_timestamp=ts,
    )
    jsonl_1 = jsonl_path.read_bytes()

    assert len(docs) == 3 and len(pages) == 3
    by_fy = {d.fiscal_year: d for d in docs}
    for fy in (2022, 2023, 2024):
        assert by_fy[fy].pdf_page_count == 1
        assert by_fy[fy].pages_processed == 1
        assert by_fy[fy].page_coverage_ratio == 1.0

    # Scan 2023 en français (`fra`) avec traçabilité complète
    d23 = by_fy[2023]
    assert d23.extraction_method == METHOD_OCR
    assert d23.ocr_engine == "tesseract"
    assert d23.ocr_language == "fra"
    assert d23.ocr_engine_version != ""
    assert d23.document_status == STATUS_NEEDS_REVIEW
    p23 = next(p for p in pages if p.document_id == d23.document_id)
    assert p23.ocr_requested_language == "fra"
    assert p23.ocr_language == "fra"
    assert p23.ocr_dpi == 300
    assert p23.ocr_mean_confidence is not None and p23.ocr_mean_confidence > 80.0
    assert p23.ocr_word_count is not None and p23.ocr_word_count > 400
    assert p23.ocr_low_conf_word_ratio is not None
    assert p23.needs_human_review is True
    assert any("validation humaine" in w for w in p23.warnings)

    # JSONL contient raw_text ET normalized_text séparément
    records = [json.loads(ln) for ln in jsonl_path.read_text(encoding="utf-8").splitlines()]
    assert all("raw_text" in r and "normalized_text" in r and r["raw_text"] for r in records)

    # Déterminisme strict
    inv2, pq2, rep2 = tmp_path / "inv2.csv", tmp_path / "pq2.csv", tmp_path / "rep2.md"
    run_ingestion_pipeline(
        input_dir=FILTISAC_RAW_DIR,
        workspace_root=ROOT,
        inventory_csv_path=inv2,
        page_quality_csv_path=pq2,
        report_md_path=rep2,
        raw_text_jsonl_path=jsonl_path,
        visual_review_dir=vis_dir,
        ingestion_timestamp=ts,
    )
    assert inv1.read_bytes() == inv2.read_bytes()
    assert pq1.read_bytes() == pq2.read_bytes()
    assert rep1.read_bytes() == rep2.read_bytes()
    assert jsonl_1 == jsonl_path.read_bytes()

    inv_df = pd.read_csv(inv1, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    for col in (
        "pdf_page_count",
        "pages_processed",
        "pages_with_text",
        "pages_requiring_ocr",
        "pages_failed",
        "page_coverage_ratio",
    ):
        assert col in inv_df.columns
