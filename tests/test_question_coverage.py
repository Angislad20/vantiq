from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from financial_generation.benchmark import FIXTURE_PATH as SYNTHETIC_CONTEXT_FIXTURE_PATH
from financial_generation.benchmark import build_synthetic_package
from financial_qa.contracts_question_coverage import (
    CoverageEvidence,
    CoverageEvidencePackage,
    QuestionCoverage,
    QuestionRequirement,
    StructuredQuestion,
)
from financial_qa.question_classifier import classify_question
from financial_qa.question_coverage import (
    QuestionCoverageEngine,
    coverage_package_from_evidence_package,
    question_fingerprint,
)

ROOT = Path(__file__).resolve().parents[1]
REFERENCE_PATH = ROOT / "tests/fixtures/question_coverage_reference.json"
ENGINE = QuestionCoverageEngine()


def _reference_data() -> dict[str, object]:
    return json.loads(REFERENCE_PATH.read_text(encoding="utf-8"))


def _scenario_inputs(scenario: dict[str, object], inventories: dict[str, list[dict[str, object]]]):
    scenario_id = str(scenario["question_id"])
    rows = inventories[scenario_id]
    evidence = tuple(
        CoverageEvidence(
            evidence_id=str(row["evidence_id"]),
            family=row["family"],  # type: ignore[arg-type]
            entity_id=row.get("scope", {}).get("entity"),  # type: ignore[union-attr]
            fiscal_years=tuple(row.get("scope", {}).get("fiscal_years") or ()),  # type: ignore[union-attr]
            source_type=row.get("scope", {}).get("source_type"),  # type: ignore[union-attr]
            epistemic_status=str(row["epistemic_status"]),
            verification_status=str(row["verification_status"]),
            concept_key=row.get("concept_key"),  # type: ignore[arg-type]
            metric_code=row.get("metric_code"),  # type: ignore[arg-type]
            linked_requirement_key=(
                row.get("requirement_key")
                or row.get("scope", {}).get("requirement_key")
            ),  # type: ignore[union-attr,arg-type]
            extraction_method=row.get("extraction_method"),  # type: ignore[arg-type]
            unit_status=row.get("unit_status"),  # type: ignore[arg-type]
            authorized_financial_value=row.get("authorized_financial_value"),  # type: ignore[arg-type]
        )
        for row in rows
    )
    entities = {item.entity_id for item in evidence if item.entity_id}
    entity = next(iter(entities)) if len(entities) == 1 else None
    qa = CoverageEvidencePackage(
        request_id=scenario_id,
        entity_id=entity,
        answerability_status=scenario["qa_answerability_status"],  # type: ignore[arg-type]
        evidence=evidence,
    )
    question = StructuredQuestion(
        request_id=scenario_id,
        text=str(scenario["question"]),
        language=scenario["language"],  # type: ignore[arg-type]
        entity_id=entity,
        classified_intent=classify_question(str(scenario["question"])),
    )
    return question, qa


def _all_reference_results():
    data = _reference_data()
    inventories = data["evidence_inventories"]
    outcomes = []
    for scenario in data["scenarios"]:
        question, package = _scenario_inputs(scenario, inventories)
        outcomes.append((scenario, package, ENGINE.evaluate(question, package)))
    return data, outcomes


def test_reference_dataset_all_20_scenarios_and_zero_abstention_false_positives():
    _, outcomes = _all_reference_results()
    assert len(outcomes) == 20

    correct_eligibility = sum(
        coverage.eligibility == scenario["eligibility"]
        for scenario, _, coverage in outcomes
    )
    false_positive_abstentions = sum(
        coverage.eligibility == "abstention_authorized"
        and scenario["eligibility"] != "abstention_authorized"
        for scenario, _, coverage in outcomes
    )
    expected_abstentions = sum(
        scenario["eligibility"] == "abstention_authorized"
        for scenario, _, _ in outcomes
    )
    actual_abstentions = sum(
        coverage.eligibility == "abstention_authorized"
        for _, _, coverage in outcomes
    )

    assert correct_eligibility == 15
    assert false_positive_abstentions == 0
    assert expected_abstentions == actual_abstentions == 2


def test_reference_decomposition_and_requirement_counts_are_reportable():
    _, outcomes = _all_reference_results()
    decomposition_matches = sum(
        coverage.decomposition_status == scenario["decomposition_status"]
        for scenario, _, coverage in outcomes
    )
    expected_requirements = sum(len(scenario["requirements"]) for scenario, _, _ in outcomes)
    actual_requirements = sum(len(coverage.requirements) for _, _, coverage in outcomes)

    assert decomposition_matches == 19
    assert expected_requirements == actual_requirements == 24


def test_engine_does_not_copy_reference_annotations_into_inputs():
    data, outcomes = _all_reference_results()
    scenario_ids = {scenario["question_id"] for scenario, _, _ in outcomes}
    assert scenario_ids == set(data["evidence_inventories"])
    for _scenario, package, coverage in outcomes:
        assert all(not hasattr(item, "allowed_use") for item in package.evidence)
        assert all(not hasattr(item, "raw_value") for item in package.evidence)
        assert all(not hasattr(item, "annotation_rule") for item in coverage.requirements)
        assert all(not hasattr(item, "eligibility") for item in package.evidence)


def test_all_rendered_references_are_existing_package_ids():
    _, outcomes = _all_reference_results()
    for _, package, coverage in outcomes:
        allowed = {item.evidence_id for item in package.evidence}
        for requirement in coverage.requirements:
            assert set(requirement.supporting_evidence_ids) <= allowed
            assert set(requirement.candidate_evidence_ids) <= allowed
            assert set(requirement.blocking_reference_ids) <= allowed


def test_candidate_only_unit_and_untyped_ocr_cases_remain_undetermined():
    _, outcomes = _all_reference_results()
    by_id = {scenario["question_id"]: coverage for scenario, _, coverage in outcomes}
    b14 = by_id["B14-UNIT-UNCERTAIN"]
    b18 = by_id["B18-LOW-OCR"]

    assert b14.eligibility == "undetermined"
    assert b14.requirements[0].candidate_evidence_ids == ("OBS-0014",)
    assert not b14.requirements[0].supporting_evidence_ids
    assert not b14.requirements[0].blocking_reference_ids
    assert b18.eligibility == "undetermined"
    assert b18.requirements[0].candidate_evidence_ids == ("OBS-0018",)


def test_conditional_evidence_can_answer_conditional_status_without_authorizing_abstention():
    _, outcomes = _all_reference_results()
    by_id = {scenario["question_id"]: coverage for scenario, _, coverage in outcomes}

    for scenario_id in ("B13-CONDITIONAL", "QC-CONDITIONAL-FR-010"):
        coverage = by_id[scenario_id]
        assert coverage.eligibility == "partial_response_preferred"
        assert coverage.requirements[0].support_status == "supported_with_reservation"
        assert coverage.response_coverage == "complete_with_reservation"


def test_contradiction_answers_discrepancy_not_cause():
    _, outcomes = _all_reference_results()
    coverage = next(result for scenario, _, result in outcomes if scenario["question_id"] == "B04-CONTRADICTION")

    assert coverage.eligibility == "partial_response_preferred"
    assert coverage.requirements[0].support_status == "supported_with_reservation"
    assert coverage.requirements[1].support_status == "unsupported"
    assert not coverage.requirements[1].blocking_reference_ids


def test_explicit_gap_can_be_answer_evidence_but_exact_causal_gap_blocks_cause():
    _, outcomes = _all_reference_results()
    by_id = {scenario["question_id"]: coverage for scenario, _, coverage in outcomes}

    explicit_gap = by_id["QC-EXPLICIT-GAP-FR-008"]
    assert explicit_gap.requirements[0].support_status == "supported"
    assert explicit_gap.requirements[0].supporting_evidence_ids == ("SYN-GAP-QC008-CAUSE",)

    causal = by_id["QC-CAUSAL-FR-004"]
    assert causal.eligibility == "undetermined"
    assert causal.requirements[1].support_status == "blocked_by_gap"
    assert causal.requirements[1].blocking_reference_ids == ("SYN-GAP-QC004-CAUSE",)


def test_exact_typed_blockers_authorize_only_the_two_annotated_synthetic_cases():
    _, outcomes = _all_reference_results()
    authorized = {
        scenario["question_id"]: coverage
        for scenario, _, coverage in outcomes
        if coverage.eligibility == "abstention_authorized"
    }
    assert set(authorized) == {"QC-ABSTAIN-UNIT-FR-013", "QC-ABSTAIN-CAUSE-EN-014"}
    for coverage in authorized.values():
        assert coverage.decomposition_status == "complete"
        assert coverage.response_coverage == "none"
        assert all(
            item.support_status == "blocked_by_gap" and item.blocking_reference_ids
            for item in coverage.requirements
        )
    unit_requirement = authorized["QC-ABSTAIN-UNIT-FR-013"].requirements[0]
    assert unit_requirement.candidate_evidence_ids == ("SYN-OBS-QC013-CANDIDATE",)
    assert "SYN-GAP-QC013-UNIT-VALIDATION" not in unit_requirement.candidate_evidence_ids


def test_partial_global_answerability_alone_does_not_authorize_abstention():
    data = _reference_data()
    scenario = next(item for item in data["scenarios"] if item["question_id"] == "QC-ABSTAIN-UNIT-FR-013")
    question, package = _scenario_inputs(scenario, data["evidence_inventories"])
    fully_answerable = replace(package, answerability_status="fully_answerable")

    result = ENGINE.evaluate(question, fully_answerable)
    assert package.answerability_status == "partially_answerable"
    assert result.eligibility == "undetermined"
    assert "QCR-COVERAGE-ANSWERABILITY-MISMATCH" in result.reason_codes


def test_not_answerable_context_is_not_turned_into_partial_abstention_authorization():
    data = _reference_data()
    scenario = next(item for item in data["scenarios"] if item["question_id"] == "QC-ABSTAIN-CAUSE-EN-014")
    question, package = _scenario_inputs(scenario, data["evidence_inventories"])
    not_answerable = replace(package, answerability_status="not_answerable")

    result = ENGINE.evaluate(question, not_answerable)
    assert result.eligibility == "undetermined"
    assert "QCR-NOT_ANSWERABLE-USES-SYSTEM-PATH" in result.reason_codes


def test_mislinked_gap_does_not_authorize_abstention():
    data = _reference_data()
    scenario = next(item for item in data["scenarios"] if item["question_id"] == "QC-ABSTAIN-UNIT-FR-013")
    question, package = _scenario_inputs(scenario, data["evidence_inventories"])
    altered_evidence = tuple(
        replace(item, linked_requirement_key="OTHER-REQUEST:R01")
        if item.family == "missing_information"
        else item
        for item in package.evidence
    )
    altered = replace(package, evidence=altered_evidence)

    result = ENGINE.evaluate(question, altered)
    assert result.eligibility == "undetermined"
    assert all(item.support_status != "blocked_by_gap" for item in result.requirements)


@pytest.mark.parametrize(
    ("question_text", "concept", "year", "entity"),
    [
        ("What revenue was reported for 2024?", "revenue", 2023, "SYNTHETIC_ENTITY"),
        ("What revenue was reported for 2024?", "net_income", 2024, "SYNTHETIC_ENTITY"),
        ("What revenue was reported for 2024?", "revenue", 2024, "OTHER_SYNTHETIC_ENTITY"),
    ],
)
def test_metric_links_require_exact_concept_period_and_entity(question_text, concept, year, entity):
    request = StructuredQuestion(
        request_id="REQ-METRIC-001",
        text=question_text,
        language="en",
        entity_id="SYNTHETIC_ENTITY",
        classified_intent=classify_question(question_text),
    )
    evidence = CoverageEvidence(
        evidence_id="SYN-OBS-METRIC-001",
        family="primary_observation",
        entity_id=entity,
        fiscal_years=(year,),
        source_type="synthetic_primary_document",
        epistemic_status="confirmed",
        verification_status="reviewed",
        metric_code=concept,
    )
    package = CoverageEvidencePackage(
        request_id=request.request_id,
        entity_id="SYNTHETIC_ENTITY",
        answerability_status="fully_answerable",
        evidence=(evidence,),
    )

    result = ENGINE.evaluate(request, package)
    requirement = result.requirements[0]
    if concept == "revenue" and year == 2024 and entity == "SYNTHETIC_ENTITY":
        assert requirement.support_status == "supported"
        assert requirement.supporting_evidence_ids == ("SYN-OBS-METRIC-001",)
    else:
        assert result.eligibility == "undetermined"
        assert not requirement.supporting_evidence_ids


def test_candidate_primary_evidence_is_not_promoted_to_a_metric_match():
    request = StructuredQuestion(
        request_id="REQ-UNMAPPED-001",
        text="What revenue was reported for 2024?",
        language="en",
        entity_id="SYNTHETIC_ENTITY",
        classified_intent=classify_question("What revenue was reported for 2024?"),
    )
    evidence = CoverageEvidence(
        evidence_id="SYN-OBS-UNMAPPED-001",
        family="primary_observation",
        entity_id="SYNTHETIC_ENTITY",
        fiscal_years=(2024,),
        source_type="synthetic_primary_document",
        epistemic_status="confirmed",
        verification_status="reviewed",
    )
    package = CoverageEvidencePackage("REQ-UNMAPPED-001", "SYNTHETIC_ENTITY", "fully_answerable", (evidence,))
    result = ENGINE.evaluate(request, package)

    assert result.eligibility == "undetermined"
    assert result.requirements[0].candidate_evidence_ids == ("SYN-OBS-UNMAPPED-001",)
    assert not result.requirements[0].supporting_evidence_ids


def test_actual_synthetic_financial_qa_evidencepackage_adapter_omits_raw_values():
    fixture = json.loads(SYNTHETIC_CONTEXT_FIXTURE_PATH.read_text(encoding="utf-8"))
    scenario = next(item for item in fixture["scenarios"] if item["id"] == "B10-POSITIVE-XOF")
    package = build_synthetic_package(scenario)
    view = coverage_package_from_evidence_package(package)
    question = StructuredQuestion(
        request_id=package.question_id,
        text=package.original_question,
        language="fr",
        entity_id="SYNTHETIC_ENTITY",
        classified_intent=package.classified_intent,
    )

    result = ENGINE.evaluate(question, package)
    assert view.request_id == package.question_id
    assert result.eligibility == "partial_response_preferred"
    assert result.requirements[0].supporting_evidence_ids
    assert all(not hasattr(item, "raw_value") for item in view.evidence)
    assert all(not hasattr(item, "amount_xof") for item in view.evidence)


def test_request_id_mismatch_is_rejected():
    question = StructuredQuestion("REQ-A", "Quel montant est publié ?", "fr", "SYNTHETIC_ENTITY")
    package = CoverageEvidencePackage("REQ-B", "SYNTHETIC_ENTITY", "partially_answerable", ())

    with pytest.raises(ValueError, match="request_id mismatch"):
        ENGINE.evaluate(question, package)


def test_changed_question_has_a_different_fingerprint():
    assert question_fingerprint("What revenue was reported for 2024?") != question_fingerprint(
        "What revenue was reported for 2023?"
    )


def test_contracts_reject_malformed_or_duplicate_references():
    with pytest.raises(ValueError, match="valid reference identifier"):
        CoverageEvidence(
            evidence_id=" bad id",
            family="primary_observation",
            entity_id="SYNTHETIC_ENTITY",
            fiscal_years=(2024,),
            source_type="synthetic_primary_document",
            epistemic_status="confirmed",
            verification_status="reviewed",
        )

    with pytest.raises(ValueError, match="boolean or absent"):
        CoverageEvidence(
            evidence_id="OBS-BAD-FLAG",
            family="primary_observation",
            entity_id="SYNTHETIC_ENTITY",
            fiscal_years=(2024,),
            source_type="synthetic_primary_document",
            epistemic_status="confirmed",
            verification_status="reviewed",
            authorized_financial_value=0,  # type: ignore[arg-type]
        )

    with pytest.raises(ValueError, match="unique"):
        CoverageEvidencePackage(
            "REQ-DUP",
            "SYNTHETIC_ENTITY",
            "partially_answerable",
            (
                CoverageEvidence("OBS-DUP", "primary_observation", "SYNTHETIC_ENTITY", (2024,), "synthetic",
                                 "confirmed", "reviewed"),
                CoverageEvidence("OBS-DUP", "primary_observation", "SYNTHETIC_ENTITY", (2024,), "synthetic",
                                 "confirmed", "reviewed"),
            ),
        )

    with pytest.raises(ValueError, match="invalid year"):
        QuestionRequirement(
            requirement_key="REQ-BAD-YEAR:R01",
            requirement_kind="metric",
            concept_key=None,
            entity_id="SYNTHETIC_ENTITY",
            fiscal_years=(2024.0,),  # type: ignore[arg-type]
            source_type="synthetic",
            required=True,
            support_status="not_assessed",
            supporting_evidence_ids=(),
            candidate_evidence_ids=(),
            blocking_reference_ids=(),
            support_rule_id="QCR-CONCEPT-CODE-NOT-PRESENT",
        )

    with pytest.raises(ValueError, match="typed reference"):
        QuestionCoverage(
            request_id="REQ-BAD",
            question_fingerprint="a" * 64,
            decomposition_rule_set_version="qcr-rules-1.0.0",
            decomposition_status="complete",
            requirements=(
                QuestionRequirement(
                    requirement_key="REQ-BAD:R01",
                    requirement_kind="metric",
                    concept_key=None,
                    entity_id="SYNTHETIC_ENTITY",
                    fiscal_years=(2024,),
                    source_type="synthetic",
                    required=True,
                    support_status="blocked_by_gap",
                    supporting_evidence_ids=(),
                    candidate_evidence_ids=(),
                    blocking_reference_ids=(),
                    support_rule_id="QCR-TYPED-GAP-EXACT-REQUIREMENT",
                ),
            ),
            eligibility="abstention_authorized",
            response_coverage="none",
            reason_codes=("QCR-ALL-REQUIREMENTS-TYPED-BLOCKED",),
            human_review_required=True,
        )
