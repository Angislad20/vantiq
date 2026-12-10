from __future__ import annotations

import json
from pathlib import Path

from document_intelligence.chunk_models import CONTENT_FINANCIAL_TABLE, EMPTY_STRUCTURED_LINK, DocumentChunk
from document_intelligence.models import METHOD_PYMUPDF, QUALITY_HIGH
from document_intelligence.retrieval_models import RetrievalFilters
from document_intelligence.retriever import DualIndexRetriever, load_chunks_from_jsonl
from financial_qa.qa_orchestrator import FinancialQAOrchestrator
from multilingual_v1.build_language_metadata import build_language_metadata
from multilingual_v1.financial_qa import MultilingualFinancialQA
from multilingual_v1.financial_terminology import expand_query, match_financial_terms
from multilingual_v1.language_detection import aggregate_language_profiles, detect_language
from multilingual_v1.ocr import choose_ocr_candidate, preferred_ocr_languages, profile_ocr_candidate
from multilingual_v1.translation_models import check_translation_integrity, make_translation_record

ROOT = Path(__file__).resolve().parents[2]


def _english_crh_chunk() -> DocumentChunk:
    fixture = json.loads(
        (ROOT / "data/reference/multilingual_v1/crh_2024_ifrs_income_statement_excerpt.json").read_text(
            encoding="utf-8"
        )
    )
    text = "\n".join(
        [
            "Consolidated Income Statement for the financial year ended December 31, 2024",
            "2024 $m 2023 $m",
            *[f"{r['label']} {r['2024']} {r['2023']}" for r in fixture["rows"]],
        ]
    )
    return DocumentChunk(
        chunk_id="CHK-CRH-IFRS-2024-P043-C001",
        document_id=fixture["corpus_id"],
        entity_id="CRH_PLC",
        entity_name=fixture["issuer"],
        fiscal_year=2024,
        document_type="annual_report",
        source_file=fixture["source_url"],
        page_number=fixture["pdf_page_number"],
        section_title=fixture["section"],
        subsection_title="",
        content_type=CONTENT_FINANCIAL_TABLE,
        extraction_method=METHOD_PYMUPDF,
        extraction_quality=QUALITY_HIGH,
        needs_human_review=False,
        raw_text_hash="fixture-source-excerpt",
        normalized_page_hash="fixture-source-excerpt",
        chunk_text=text,
        chunk_hash="fixture-source-excerpt",
        chunk_index=0,
        total_chunks=1,
        created_at="2026-12-09T00:00:00Z",
        char_count=len(text),
        word_count=len(text.split()),
        line_count=len(text.splitlines()),
        layout_mode="single_stream",
        layout_column=0,
        visual_render_path="",
        page_store_path="data/reference/multilingual_v1/crh_2024_ifrs_income_statement_excerpt.json",
        table_structure=None,
        structured_data_link=EMPTY_STRUCTURED_LINK,
        warnings=("Authentic published excerpt; see source URL and page in corpus fixture.",),
        detected_language="en",
        language_confidence=0.95,
        language_detector_version="vantiq-heuristic-fr-en-1.0.0",
        language_review_required=False,
    )


def _retriever() -> tuple[DualIndexRetriever, list[DocumentChunk]]:
    french = load_chunks_from_jsonl(ROOT / "data/processed/document_intelligence/document_chunks.jsonl")
    filtered = [c for c in french if c.fiscal_year == 2024 and "COMPTE DE RESULTAT" in c.section_title.upper()]
    if not filtered:
        filtered = [c for c in french if c.detected_language == "fr"]
    chunks = [*filtered, _english_crh_chunk()]
    return DualIndexRetriever(chunks), chunks


def test_language_detection_is_cautious_for_numeric_and_short_text() -> None:
    assert detect_language("2024 35,572 (1,076) FCFA").language == "unknown"
    assert detect_language("Revenue in 2024").language == "en"
    assert detect_language("Résultat exploitation 2024").language == "fr"
    mixed = detect_language("Operating profit résultat d'exploitation for year")
    assert mixed.language == "mixed"
    assert mixed.human_review_required is True
    profiles = [
        detect_language("Revenue and operating profit for the year"),
        detect_language("Le résultat net de la société"),
    ]
    assert aggregate_language_profiles(profiles).language == "mixed"


def test_ocr_model_language_is_not_document_language() -> None:
    profile = detect_language("Revenue and operating profit for the financial year")
    assert preferred_ocr_languages(profile) == ("eng",)
    candidate = profile_ocr_candidate("fra", "eng", "Revenue and operating profit for the year", 91.0)
    selected, warnings = choose_ocr_candidate([candidate])
    assert selected is not None
    assert selected.requested_language == "fra"
    assert selected.actual_language == "eng"
    assert selected.detected_language == "en"
    assert any("Modèle demandé 'fra'" in w for w in warnings)
    assert profile_ocr_candidate("fra+eng", "eng", "Revenue and income for the year", 80.0).actual_language == "eng"


def test_terminology_is_versioned_and_ambiguous_concepts_are_withheld() -> None:
    revenue = expand_query("What was revenue in 2024?", source_language="en", target_language="fr", framework="IFRS")
    assert "chiffre d'affaires" in revenue.expanded_query
    assert "revenue" in revenue.concept_keys
    assert revenue.terminology_version == "vantiq-financial-terms-1.0.0"
    assert any("contextuel" in warning for warning in revenue.warnings)

    debt = expand_query("What was net debt in 2024?", source_language="en", target_language="fr", framework="IFRS")
    assert debt.added_terms == ()
    assert debt.withheld_ambiguous_concepts == ("net_financial_debt",)
    assert match_financial_terms("net debt")[0].mapping_status == "ambiguous"


def test_translation_model_preserves_original_and_checks_protected_values() -> None:
    original = "Revenue was 35,572 $m in 2024, or (1,076) USD tax expense, source DOC-1 page 43."
    translated = "Le chiffre d'affaires était de 35,572 $m en 2024, avec (1,076) USD d'impôt, source DOC-1 page 43."
    valid, source_tokens, target_tokens = check_translation_integrity(original, translated)
    assert valid
    assert source_tokens == target_tokens
    bad = "Le chiffre d'affaires était de 35,572 $m en 2024, avec (1,067) USD d'impôt."
    assert check_translation_integrity(original, bad)[0] is False
    record = make_translation_record(
        translation_id="TR-1",
        source_document_id="DOC-1",
        source_page_number=43,
        source_chunk_id="CHK-1",
        source_language="en",
        target_language="fr",
        original_text=original,
        translated_text=bad,
    )
    assert record.integrity_status == "failed"
    assert record.human_review_required is True
    assert record.original_text == original


def test_bilingual_retrieval_all_four_language_directions_and_filters() -> None:
    from multilingual_v1.retrieval import MultilingualRetriever

    retriever, _ = _retriever()
    adapter = MultilingualRetriever(retriever)

    cases = [
        ("operating profit 2024", "en", "english"),
        ("operating profit 2024", "fr", "french"),
        ("résultat d'exploitation 2024", "fr", "french"),
        ("résultat d'exploitation 2024", "en", "english"),
    ]
    for question, language, source in cases:
        framework = "IFRS" if language == "en" else "SYSCOHADA"
        result = adapter.search_primary(
            question,
            filters=RetrievalFilters(languages=(language,)),
            framework=framework,
        )
        assert result.query_language.language in {"fr", "en"}
        assert len(result.searches) == 2
        matching = [p for search in result.searches for p in search.response.results if p.detected_language == language]
        search_states = [(s.target_language, s.response.abstention_reason) for s in result.searches]
        assert matching, (question, language, search_states)
        if source == "english":
            assert any(p.document_id.startswith("CRH_IFRS_AR_2024") for p in matching)
        else:
            assert any(p.entity_id == "FILTISAC_CI" for p in matching)


def test_bilingual_qa_adapter_retains_original_question_and_evidence_language() -> None:
    orchestrator = FinancialQAOrchestrator.from_workspace(ROOT)
    adapter = MultilingualFinancialQA(orchestrator)
    result = adapter.process_question("What was revenue in 2024?", response_language="fr")
    assert result.question_language.language == "en"
    assert result.response_language == "fr"
    assert result.evidence_package.original_question == "What was revenue in 2024?"
    assert result.evidence_package.question_language == "en"
    assert result.evidence_package.response_language == "fr"
    revenue_observations = {obs.evidence_id for obs in result.evidence_package.financial_observations}
    assert any(
        language.evidence_id in revenue_observations and language.language == "fr"
        for language in result.evidence_package.evidence_languages
    )
    assert "revenue" in result.evidence_package.classified_intent.requested_metrics
    assert result.translation_engine_status == "not_configured"


def test_language_metadata_sidecar_does_not_rewrite_legacy_files(tmp_path: Path) -> None:
    records = build_language_metadata(ROOT, tmp_path / "language_metadata.jsonl")
    assert records
    assert any(r["record_kind"] == "document_language" and r["detected_language"] == "fr" for r in records)
    expected_chunk_id = "CHK-FILTISAC_CI-FY2024-AC9B3CF0-P001-C009"
    assert any(
        r["record_kind"] == "chunk_language" and r["chunk_id"] == expected_chunk_id
        for r in records
    )
    assert len((tmp_path / "language_metadata.jsonl").read_text(encoding="utf-8").splitlines()) == len(records)

