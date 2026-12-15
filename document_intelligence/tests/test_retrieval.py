"""Tests unitaires et d’intégration de la recherche documentaire."""

from __future__ import annotations

from pathlib import Path

import pytest

from document_intelligence.chunk_models import CONTENT_CERTIFICATION_FOOTER, CONTENT_FINANCIAL_TABLE
from document_intelligence.retrieval_evaluator import load_benchmark_questions, run_retrieval_evaluation
from document_intelligence.retrieval_models import (
    FLAG_ANALYTICAL_NOT_PUBLISHED,
    FLAG_DASH_OR_BLANK_CELLS,
    FLAG_NON_AUTHORITATIVE_TABLE,
    FLAG_OCR_HUMAN_REVIEW,
    FLAG_UNCONFIRMED_UNIT,
    RELIABILITY_ANALYTICAL_PROVISIONAL,
    RELIABILITY_PRIMARY_OCR_REVIEW,
    SCOPE_ANALYTICAL,
    SCOPE_BOTH_SEPARATED,
    SCOPE_PRIMARY,
    SOURCE_ANALYTICAL_FINDING,
    SOURCE_PRIMARY_DOCUMENT,
    RetrievalFilters,
)
from document_intelligence.retriever import (
    VARIANT_BM25_METADATA,
    VARIANT_BM25_RAW,
    DualIndexRetriever,
)

ROOT = Path(__file__).resolve().parents[2]
BENCHMARK_JSON = ROOT / "data" / "reference" / "retrieval" / "filtisac_retrieval_benchmark.json"


@pytest.fixture(scope="module")
def retriever() -> DualIndexRetriever:
    return DualIndexRetriever.from_workspace(ROOT)


def test_exact_search_terms_and_spaced_financial_amounts(retriever: DualIndexRetriever):
    """Vérifie la recherche exacte sur des rubriques et des montants à espaces."""
    resp_hao = retriever.search_primary("Résultat HAO 18 862 687 en 2024", top_k=3)
    assert not resp_hao.no_relevant_result
    assert resp_hao.results[0].passage_id == "CHK-FILTISAC_CI-FY2024-AC9B3CF0-P001-C009"
    assert "18 862 687" in resp_hao.results[0].text

    resp_eq = retriever.search_primary("Fonds propres 15 237 219 786 FCFA", top_k=3)
    assert not resp_eq.no_relevant_result
    assert resp_eq.results[0].passage_id == "CHK-FILTISAC_CI-FY2024-AC9B3CF0-P001-C011"

    resp_debt = retriever.search_primary("Nouv. Emprunts - 661 845", top_k=3)
    assert not resp_debt.no_relevant_result
    assert resp_debt.results[0].passage_id == "CHK-FILTISAC_CI-FY2024-AC9B3CF0-P001-C004"


def test_synonyms_and_natural_analyst_formulations(retriever: DualIndexRetriever):
    """Vérifie que les synonymes financiers absents des PDF sont résolus par V4 (et échouent en V1 brut)."""
    # 'EBITDA' est totalement absent des PDF (qui impriment "Excedent brut D'exploitation")
    raw_ebitda = retriever.search_primary("EBITDA 2024", top_k=3, variant_id=VARIANT_BM25_RAW)
    v4_ebitda = retriever.search_primary("Quel est l'EBITDA de FILTISAC en 2024 ?", top_k=3)
    assert raw_ebitda.no_relevant_result or "C009" not in (
        raw_ebitda.results[0].passage_id if raw_ebitda.results else ""
    )
    assert not v4_ebitda.no_relevant_result
    assert v4_ebitda.results[0].passage_id == "CHK-FILTISAC_CI-FY2024-AC9B3CF0-P001-C009"

    # 'auditeurs' -> 'Commissaires aux comptes'
    v4_cac = retriever.search_primary("attestation des auditeurs sur les comptes 2022", top_k=3)
    assert not v4_cac.no_relevant_result
    assert v4_cac.results[0].passage_id == "CHK-FILTISAC_CI-FY2022-F3828776-P001-C007"

    # 'amortissements' -> 'amort.'
    v4_amort = retriever.search_primary("dotations aux amortissements en 2022", top_k=3)
    assert not v4_amort.no_relevant_result
    assert v4_amort.results[0].passage_id == "CHK-FILTISAC_CI-FY2022-F3828776-P001-C004"


def test_metadata_filters_by_year_comparative_document_section_and_type(retriever: DualIndexRetriever):
    """Vérifie le filtrage déterministe strict sur exercice, comparatifs, document, section et type."""
    f_2023 = RetrievalFilters(fiscal_years=(2023,), content_types=(CONTENT_FINANCIAL_TABLE,))
    r_2023 = retriever.search_primary("chiffre d'affaires", top_k=10, filters=f_2023)
    assert len(r_2023.results) > 0
    assert all(p.fiscal_year == 2023 and p.content_type == CONTENT_FINANCIAL_TABLE for p in r_2023.results)

    # Filtre strict sur 2021 sans comparatifs -> 0 candidat ; avec include_comparative_years=True -> chunks 2022 !
    r_2021_strict = retriever.search_primary(
        "résultat net", top_k=5, filters=RetrievalFilters(fiscal_years=(2021,), include_comparative_years=False)
    )
    assert r_2021_strict.no_relevant_result
    assert r_2021_strict.total_candidates_after_filter == 0

    r_2021_comp = retriever.search_primary(
        "résultat net", top_k=5, filters=RetrievalFilters(fiscal_years=(2021,), include_comparative_years=True)
    )
    assert not r_2021_comp.no_relevant_result
    assert all(2021 in p.covered_fiscal_years and p.fiscal_year == 2022 for p in r_2021_comp.results)

    # Filtre par document_id et section_query
    f_doc_sec = RetrievalFilters(
        document_ids=("DOC-FILTISAC_CI-FY2024-AC9B3CF0",),
        section_query="BILAN",
    )
    r_bilan = retriever.search_primary("immobilisations et dettes", top_k=5, filters=f_doc_sec)
    assert len(r_bilan.results) == 1
    assert r_bilan.results[0].passage_id == "CHK-FILTISAC_CI-FY2024-AC9B3CF0-P001-C003"

    # Filtre par content_type = certification_footer
    r_ftr = retriever.search_primary(
        "normes comptables", top_k=5, filters=RetrievalFilters(content_types=(CONTENT_CERTIFICATION_FOOTER,))
    )
    assert len(r_ftr.results) == 3
    assert all(p.content_type == CONTENT_CERTIFICATION_FOOTER for p in r_ftr.results)


def test_out_of_corpus_queries_explicitly_signal_no_relevant_result(retriever: DualIndexRetriever):
    """Vérifie l'abstention explicite même lorsque 'FILTISAC' et '2024' figurent dans la question."""
    for ooc_query in (
        "Quel est le cours de bourse BRVM et le multiple PER de FILTISAC en 2024 ?",
        "Quel est l'effectif salarié permanent par usine et la pyramide des âges chez FILTISAC en 2024 ?",
        "Quelles informations manquent pour réaliser une due diligence financière complète ?",
        "   ",
    ):
        resp = retriever.search_primary(ooc_query, top_k=5, variant_id=VARIANT_BM25_METADATA)
        assert resp.no_relevant_result is True
        assert resp.results == ()
        assert resp.abstention_reason != ""


def test_strict_separation_between_primary_documents_and_analytical_findings(retriever: DualIndexRetriever):
    """Vérifie que les constats analytiques ne sont jamais confondus avec des textes publiés."""
    dual = retriever.search(
        "Quelle anomalie touche la trésorerie nette de clôture 2023 ?",
        top_k=3,
        index_scope=SCOPE_BOTH_SEPARATED,
    )
    assert dual.primary_response is not None
    assert dual.analytical_response is not None

    for p in dual.primary_response.results:
        assert p.source_kind == SOURCE_PRIMARY_DOCUMENT
        assert p.passage_id.startswith("CHK-")
        assert FLAG_ANALYTICAL_NOT_PUBLISHED not in p.sensitivity_flags

    for a in dual.analytical_response.results:
        assert a.source_kind == SOURCE_ANALYTICAL_FINDING
        assert a.passage_id.startswith(("ANOM-", "ISSUE-"))
        assert FLAG_ANALYTICAL_NOT_PUBLISHED in a.sensitivity_flags
        assert "jamais publiée telle quelle" in a.authority_notice

    only_prim = retriever.search("anomalie trésorerie 2023", index_scope=SCOPE_PRIMARY)
    assert only_prim.primary_response is not None and only_prim.analytical_response is None

    only_anal = retriever.search("anomalie A006 trésorerie 2023", index_scope=SCOPE_ANALYTICAL)
    assert only_anal.primary_response is None and only_anal.analytical_response is not None
    top_anal_ids = {p.passage_id for p in only_anal.analytical_response.results[:3]}
    assert "ANOM-A006" in top_anal_ids or "ISSUE-CASH-2023" in top_anal_ids


def test_traceability_metadata_conservation_and_sensitive_case_flags(retriever: DualIndexRetriever):
    """Vérifie la traçabilité PDF/page/observations et les garde-fous OCR, unités et tirets."""
    # 1. Tous les résultats 2023 conservent needs_human_review=True
    r_ocr = retriever.search_primary(
        "bilan et flux de trésorerie",
        top_k=10,
        filters=RetrievalFilters(fiscal_years=(2023,)),
    )
    assert len(r_ocr.results) > 0
    for p in r_ocr.results:
        assert p.needs_human_review is True
        assert p.reliability_level == RELIABILITY_PRIMARY_OCR_REVIEW
        assert FLAG_OCR_HUMAN_REVIEW in p.sensitivity_flags
        assert p.page_number == 1
        assert (ROOT / p.source_file).is_file()

    # 2. Affectation 2022 : unité non confirmée + tirets/cellules vides + non-autorité de calcul
    r_app22 = retriever.search_primary("projet d'affectation du résultat 2022 réserve légale dividendes", top_k=3)
    top_app = r_app22.results[0]
    assert top_app.passage_id == "CHK-FILTISAC_CI-FY2022-F3828776-P001-C006"
    assert top_app.unit_status == "unconfirmed_in_table"
    assert top_app.has_dash_or_blank_cells is True
    assert FLAG_UNCONFIRMED_UNIT in top_app.sensitivity_flags
    assert FLAG_DASH_OR_BLANK_CELLS in top_app.sensitivity_flags
    assert FLAG_NON_AUTHORITATIVE_TABLE in top_app.sensitivity_flags
    assert "financial_engine/" in top_app.authority_notice
    assert set(top_app.linked_observation_ids) == {"OBS-0343", "OBS-0344", "OBS-0345"}

    # 3. Dans l'index analytique, A008 / A009 / ISSUE-UNIT-APPROP-22-23 portent le niveau provisoire non confirmé
    r_unit_anal = retriever.search_analytical("unité affectation du résultat 2022 2023 A008 A009", top_k=5)
    by_id = {p.passage_id: p for p in r_unit_anal.results}
    assert by_id["ANOM-A008"].reliability_level == RELIABILITY_ANALYTICAL_PROVISIONAL
    assert FLAG_UNCONFIRMED_UNIT in by_id["ANOM-A008"].sensitivity_flags


def test_benchmark_literal_evidence_integrity_and_evaluation_reproducibility(
    tmp_path: Path, retriever: DualIndexRetriever
):
    """Vérifie la présence littérale des preuves du benchmark et le déterminisme de l'évaluation."""
    if not (ROOT / "archive" / "phase2_1" / "anomaly-investigation.md").is_file():
        pytest.skip("Ce contrôle d’intégration nécessite le registre analytique local non distribué.")
    _, questions = load_benchmark_questions(BENCHMARK_JSON)
    assert len(questions) == 36
    categories = {q.category for q in questions}
    assert len(categories) == 7

    chunk_map = {c.chunk_id: c for c in retriever.primary_chunks}
    anal_map = {a.finding_id: a for a in retriever.analytical_records}

    for q in questions:
        exp_p_ids = [e.passage_id for e in q.expected_primary_chunks]
        exp_a_ids = [e.passage_id for e in q.expected_analytical_findings]
        for pid in exp_p_ids:
            assert pid in chunk_map
        for aid in exp_a_ids:
            assert aid in anal_map
        joined_text = "\n".join(chunk_map[pid].chunk_text for pid in exp_p_ids)
        for literal_ev in q.acceptable_evidence_substrings:
            assert literal_ev in joined_text, f"{q.question_id}: {literal_ev!r} absent des chunks attendus"

    csv1, md1 = tmp_path / "r1" / "eval.csv", tmp_path / "r1" / "report.md"
    csv2, md2 = tmp_path / "r2" / "eval.csv", tmp_path / "r2" / "report.md"

    run_retrieval_evaluation(
        workspace_root=ROOT,
        benchmark_json_path=BENCHMARK_JSON,
        results_csv_path=csv1,
        report_md_path=md1,
    )
    run_retrieval_evaluation(
        workspace_root=ROOT,
        benchmark_json_path=BENCHMARK_JSON,
        results_csv_path=csv2,
        report_md_path=md2,
    )

    assert csv1.read_bytes() == csv2.read_bytes()
    assert md1.read_bytes() == md2.read_bytes()
