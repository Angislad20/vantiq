"""Tests de classification, routage et construction des preuves financières."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from document_intelligence.retrieval_models import SOURCE_ANALYTICAL_FINDING, SOURCE_PRIMARY_DOCUMENT
from financial_qa.evidence_models import (
    ANSWERABILITY_FULL,
    ANSWERABILITY_NONE,
    ANSWERABILITY_PARTIAL,
    EPISTEMIC_CONFIRMED,
    EPISTEMIC_UNCONFIRMED,
    QTYPE_ANALYTICAL_FINDING,
    QTYPE_CROSS_SOURCE,
    QTYPE_DATA_AVAILABILITY,
    QTYPE_DOCUMENT_FACT,
    QTYPE_FINANCIAL_METRIC,
    QTYPE_FINANCIAL_RATIO,
    QTYPE_FINANCIAL_TREND,
    SRC_ANALYTICAL_FINDING,
    SRC_FINANCIAL_ENGINE,
    SRC_PRIMARY_DOCUMENT,
    VALID_EPISTEMIC_STATUSES,
)
from financial_qa.qa_orchestrator import (
    REALISTIC_QA_SCENARIOS,
    FinancialQAOrchestrator,
    run_qa_evaluation,
)
from financial_qa.question_classifier import classify_question

ROOT = Path(__file__).resolve().parents[2]
METRICS_CSV = ROOT / "data" / "processed" / "financial" / "financial_metrics.csv"


@pytest.fixture(scope="module")
def orchestrator() -> FinancialQAOrchestrator:
    return FinancialQAOrchestrator.from_workspace(ROOT)


def _obs_map(pkg):
    return {o.evidence_id: o for o in pkg.financial_observations}


def _metric_map(pkg):
    return {(m.metric_code, m.fiscal_year): m for m in pkg.calculated_metrics}


def test_mandatory_ten_questions_classification_routing_evidence_and_answerability(
    orchestrator: FinancialQAOrchestrator,
):
    """Vérifie le traitement des dix questions financières de référence."""
    if not (ROOT / "archive" / "phase2_1" / "anomaly-investigation.md").is_file():
        pytest.skip("Ce contrôle d’intégration nécessite le registre analytique local non distribué.")
    # 1. Quel était le chiffre d'affaires en 2024 ?
    q1 = orchestrator.process_question("Quel était le chiffre d'affaires en 2024 ?", question_id="Q01")
    assert q1.classified_intent.question_type == QTYPE_FINANCIAL_METRIC
    assert q1.classified_intent.fiscal_years == (2024,)
    assert q1.answerability_status == ANSWERABILITY_FULL
    assert _obs_map(q1)["OBS-0009"].amount_xof == "30694517000"
    assert _obs_map(q1)["OBS-0225"].amount_xof == "30694517000"
    assert q1.epistemic_summary[EPISTEMIC_CONFIRMED] > 0

    # 2. Quelle était la marge EBITDA en 2024 ?
    q2 = orchestrator.process_question("Quelle était la marge EBITDA en 2024 ?", question_id="Q02")
    assert q2.classified_intent.question_type == QTYPE_FINANCIAL_RATIO
    assert q2.answerability_status == ANSWERABILITY_FULL
    m_eb = _metric_map(q2)[("ebitda_margin", 2024)]
    assert m_eb.metric_value == "1.542"
    assert m_eb.verification_status == "reliable"
    assert m_eb.epistemic_status == EPISTEMIC_CONFIRMED

    # 3. Comment le chiffre d'affaires a-t-il évolué entre 2022 et 2024 ?
    q3 = orchestrator.process_question(
        "Comment le chiffre d'affaires a-t-il évolué entre 2022 et 2024 ?", question_id="Q03"
    )
    assert q3.classified_intent.question_type == QTYPE_FINANCIAL_TREND
    assert q3.classified_intent.fiscal_years == (2022, 2023, 2024)
    assert q3.answerability_status == ANSWERABILITY_FULL
    assert _metric_map(q3)[("revenue_growth", 2024)].metric_value == "-19.6793"
    assert any(c.contradiction_id == "CONTR-A001-REV-2023" for c in q3.contradictions)

    # 4. Pourquoi le résultat net a-t-il augmenté en 2024 ? -> PARTIAL (cause HAO absente)
    q4 = orchestrator.process_question("Pourquoi le résultat net a-t-il augmenté en 2024 ?", question_id="Q04")
    assert q4.classified_intent.question_type == QTYPE_CROSS_SOURCE
    assert q4.answerability_status == ANSWERABILITY_PARTIAL
    assert _obs_map(q4)["OBS-0259"].amount_xof == "18862687000"
    assert any(g.gap_id == "GAP-ECONOMIC-CAUSE-HAO-2024" for g in q4.missing_information)
    assert any("cause économique" in cl.lower() for cl in q4.non_asserted_claims)

    # 5. Quelle anomalie concerne la trésorerie 2023 ?
    q5 = orchestrator.process_question("Quelle anomalie concerne la trésorerie 2023 ?", question_id="Q05")
    assert q5.classified_intent.question_type == QTYPE_ANALYTICAL_FINDING
    assert q5.answerability_status == ANSWERABILITY_FULL
    assert any(c.contradiction_id == "CONTR-A006-CASH-2023" for c in q5.contradictions)
    assert any(a.finding_id == "ANOM-A006" for a in q5.analytical_findings)
    assert any(a.finding_id == "ISSUE-CASH-2023" for a in q5.analytical_findings)
    assert len(q5.retrieval_results.primary_passages) > 0

    # 6. Pourquoi le signe des nouveaux emprunts 2024 nécessite-t-il une vérification ?
    q6 = orchestrator.process_question(
        "Pourquoi le signe des nouveaux emprunts 2024 nécessite-t-il une vérification ?",
        question_id="Q06",
    )
    assert q6.classified_intent.question_type == QTYPE_ANALYTICAL_FINDING
    assert q6.answerability_status == ANSWERABILITY_FULL
    assert _obs_map(q6)["OBS-0331"].amount_xof == "-661845000"
    assert any(c.contradiction_id == "CONTR-ISSUE-SIGN-DEBT-2024" for c in q6.contradictions)
    assert any(a.finding_id == "ISSUE-SIGN-DEBT-2024" for a in q6.analytical_findings)

    # 7. Quelle est l'unité des tableaux d'affectation 2022 et 2023 ? -> PARTIAL (unconfirmed)
    q7 = orchestrator.process_question(
        "Quelle est l'unité des tableaux d'affectation 2022 et 2023 ?", question_id="Q07"
    )
    assert q7.classified_intent.question_type == QTYPE_DOCUMENT_FACT
    assert q7.answerability_status == ANSWERABILITY_PARTIAL
    assert any(o.epistemic_status == EPISTEMIC_UNCONFIRMED for o in q7.financial_observations)
    assert any(g.gap_id == "GAP-UNIT-APPROPRIATION-2022-2023" for g in q7.missing_information)

    # 8. Quelles informations manquent pour une due diligence complète ?
    q8 = orchestrator.process_question(
        "Quelles informations manquent pour une due diligence complète ?", question_id="Q08"
    )
    assert q8.classified_intent.question_type == QTYPE_DATA_AVAILABILITY
    assert q8.answerability_status == ANSWERABILITY_FULL
    gap_ids_q8 = {g.gap_id for g in q8.missing_information}
    assert "GAP-DD-NOTES-ANNEXES" in gap_ids_q8
    assert "GAP-DD-CAPEX-AND-DEBT-MATURITY" in gap_ids_q8
    assert "GAP-DD-BOUNDARY-YEARS" in gap_ids_q8

    # 9. Quelle est la situation de trésorerie après la distribution proposée en 2024 ? -> PARTIAL (pro forma)
    q9 = orchestrator.process_question(
        "Quelle est la situation de trésorerie après la distribution proposée en 2024 ?",
        question_id="Q09",
    )
    assert q9.classified_intent.question_type == QTYPE_CROSS_SOURCE
    assert q9.answerability_status == ANSWERABILITY_PARTIAL
    assert _metric_map(q9)[("pro_forma_net_cash_after_distribution", 2024)].metric_value == "-9385546800"
    assert any(g.gap_id == "GAP-PRO-FORMA-POST-DIST-2024" for g in q9.missing_information)
    assert any("pro forma" in cl.lower() for cl in q9.non_asserted_claims)

    # 10. Peut-on conclure que la performance opérationnelle s'est améliorée en 2024 ? -> FULL refutation
    q10 = orchestrator.process_question(
        "Peut-on conclure que la performance opérationnelle s'est améliorée en 2024 ?",
        question_id="Q10",
    )
    assert q10.classified_intent.question_type == QTYPE_CROSS_SOURCE
    assert q10.answerability_status == ANSWERABILITY_FULL
    assert any(
        c.contradiction_id == "CONTR-EVAL-OP-PERF-2024" and c.resolution_status == "refuted_by_data"
        for c in q10.contradictions
    )
    assert _metric_map(q10)[("ebitda_growth", 2024)].metric_value == "-84.0634"
    assert _metric_map(q10)[("operating_roa", 2024)].metric_value == "-1.5787"


def test_ambiguous_and_out_of_corpus_and_unavailable_ratios(orchestrator: FinancialQAOrchestrator):
    """Vérifie la prudence face aux questions ambiguës, hors corpus et ratios indisponibles."""
    # Questions ambiguës (aucun choix arbitraire de métrique ou d'année)
    for amb_q in ("Quelle est la marge en 2024 ?", "Quelle est la dette en 2024 ?", "Quel est le chiffre d'affaires ?"):
        pkg = orchestrator.process_question(amb_q)
        assert pkg.classified_intent.is_ambiguous is True
        assert pkg.classified_intent.ambiguity_reasons != ()
        assert pkg.answerability_status == ANSWERABILITY_PARTIAL

    # Questions hors corpus -> not_answerable même si FILTISAC et 2024 figurent dans le texte
    for ooc_q in (
        "Quel est le cours de bourse BRVM et le multiple PER de FILTISAC en 2024 ?",
        "Quel est le chiffre d'affaires de Sonatel en 2024 ?",
        "Quel était le chiffre d'affaires de FILTISAC en 2025 ?",
        "Quel est l'effectif salarié permanent par usine chez FILTISAC en 2024 ?",
    ):
        pkg = orchestrator.process_question(ooc_q)
        assert pkg.answerability_status == ANSWERABILITY_NONE
        assert pkg.missing_information != ()

    # Ratios standard indisponibles + proxies conditionnels non équivalents -> partially_answerable avec garde-fou
    cr_pkg = orchestrator.process_question("Quel est le current ratio en 2024 ?")
    assert cr_pkg.answerability_status == ANSWERABILITY_PARTIAL
    assert _metric_map(cr_pkg)[("current_ratio", 2024)].verification_status == "unavailable"
    assert _metric_map(cr_pkg)[("syscohada_short_term_liquidity_proxy", 2024)].metric_value == "3.7663"
    assert any("pas équivalents" in cl.lower() or "proxies" in cl.lower() for cl in cr_pkg.non_asserted_claims)

    fcf_pkg = orchestrator.process_question("Quel est le free cash flow en 2024 ?")
    assert fcf_pkg.answerability_status == ANSWERABILITY_PARTIAL
    assert _metric_map(fcf_pkg)[("free_cash_flow_organic_capex", 2024)].verification_status == "unavailable"
    assert _metric_map(fcf_pkg)[("cash_flow_before_financing", 2024)].metric_value == "32065820000"
    assert any("pas équivalents" in cl.lower() for cl in fcf_pkg.non_asserted_claims)


def test_full_provenance_source_separation_and_zero_recalculation(orchestrator: FinancialQAOrchestrator):
    """Vérifie qu'aucune preuve ne perd sa provenance et que chaque valeur provient de financial_metrics.csv."""
    published_df = pd.read_csv(METRICS_CSV, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    published_lookup = {
        (r["entity_id"], r["metric_code"], int(r["fiscal_year"])): (r["metric_value"], r["quality_status"])
        for r in published_df.to_dict(orient="records")
    }

    for sc in REALISTIC_QA_SCENARIOS:
        pkg = orchestrator.process_question(sc.question, question_id=sc.question_id)
        assert pkg.classified_intent.question_type == sc.expected_question_type
        assert pkg.answerability_status == sc.expected_answerability
        assert set(pkg.epistemic_summary.keys()) == set(VALID_EPISTEMIC_STATUSES)

        # Vérifier la stricte séparation des sources
        for p in pkg.retrieval_results.primary_passages:
            assert p.source_kind == SOURCE_PRIMARY_DOCUMENT
            assert p.passage_id.startswith("CHK-")
            assert (ROOT / p.document).is_file()
            assert p.page_number is not None and p.page_number >= 1

        for a in pkg.analytical_findings:
            assert a.source_kind == SOURCE_ANALYTICAL_FINDING
            assert not a.finding_id.startswith("CHK-")

        for o in pkg.financial_observations:
            assert o.evidence_id.startswith("OBS-")
            assert o.document != ""
            assert o.page_number >= 1
            assert o.section != ""

        for m in pkg.calculated_metrics:
            pub_val, pub_status = published_lookup[(m.entity_id, m.metric_code, m.fiscal_year)]
            assert m.metric_value == pub_val
            assert m.verification_status == pub_status

        for ref in pkg.source_references:
            assert ref.ref_id != ""
            assert ref.document != ""
            assert ref.reliability_level != ""


def test_classifier_required_fields_and_evaluation_reproducibility(tmp_path: Path):
    """Vérifie tous les champs du classificateur et la reproductibilité octet par octet des livrables."""
    intent = classify_question("Pourquoi le résultat net a-t-il augmenté en 2024 ?")
    assert SRC_FINANCIAL_ENGINE in intent.required_sources
    assert SRC_PRIMARY_DOCUMENT in intent.required_sources
    assert SRC_ANALYTICAL_FINDING in intent.required_sources
    assert intent.requires_cross_source_analysis is True
    assert 0.0 <= intent.classification_confidence <= 1.0

    d1, d2 = tmp_path / "run1", tmp_path / "run2"
    run_qa_evaluation(
        workspace_root=ROOT,
        results_csv_path=d1 / "eval.csv",
        report_md_path=d1 / "report.md",
        packages_jsonl_path=d1 / "packages.jsonl",
    )
    run_qa_evaluation(
        workspace_root=ROOT,
        results_csv_path=d2 / "eval.csv",
        report_md_path=d2 / "report.md",
        packages_jsonl_path=d2 / "packages.jsonl",
    )

    assert (d1 / "eval.csv").read_bytes() == (d2 / "eval.csv").read_bytes()
    assert (d1 / "report.md").read_bytes() == (d2 / "report.md").read_bytes()
    assert (d1 / "packages.jsonl").read_bytes() == (d2 / "packages.jsonl").read_bytes()
