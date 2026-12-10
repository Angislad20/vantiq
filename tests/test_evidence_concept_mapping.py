"""Tests synthétiques du catalogue conceptuel et des liens latéraux."""

from __future__ import annotations

from dataclasses import replace

import pytest

from financial_qa.contracts_evidence_mapping import (
    EvidenceConceptLink,
    EvidenceMappingContractError,
    validate_link_collection,
)
from financial_qa.evidence_concept_mapping import (
    EvidenceConceptMapper,
    EvidenceConceptMappingError,
    MetricConceptCatalogue,
    UnknownConceptKeyError,
)
from financial_qa.evidence_models import (
    ANSWERABILITY_FULL,
    QTYPE_FINANCIAL_METRIC,
    ClassifiedIntent,
    EvidencePackage,
    MetricEvidence,
    ObservationEvidence,
    RetrievalBundle,
    RoutingPlan,
)

ENTITY_ID = "SYNTHETIC_CO"
FISCAL_YEAR = 2024


def _observation(
    evidence_id: str,
    metric_code: str,
    *,
    entity_id: str | None = ENTITY_ID,
    fiscal_year: int | None = FISCAL_YEAR,
    is_primary_source: bool = True,
    verification_status: str = "reviewed",
    epistemic_status: str = "confirmed",
    reliability_level: str = "reviewed",
) -> ObservationEvidence:
    return ObservationEvidence(
        evidence_id=evidence_id,
        source_kind="structured_observation",
        entity_id=entity_id,  # type: ignore[arg-type]
        fiscal_year=fiscal_year,  # type: ignore[arg-type]
        statement="synthetic_statement",
        metric_code=metric_code,
        reported_label="synthetic label",
        raw_value="synthetic value",
        amount_xof="",
        percentage_value="",
        per_share_xof="",
        unit_label="synthetic unit",
        missing_status="reported",
        is_primary_source=is_primary_source,
        document="synthetic_document",
        page_number=1,
        section="synthetic section",
        reliability_level=reliability_level,
        verification_status=verification_status,
        epistemic_status=epistemic_status,
        flagged_check_ids=(),
        reservations=(),
    )


def _metric(
    evidence_id: str,
    metric_code: str,
    *,
    entity_id: str | None = ENTITY_ID,
    fiscal_year: int | None = FISCAL_YEAR,
    numerator_observation_ids: tuple[str, ...] = (),
    denominator_observation_ids: tuple[str, ...] = (),
    verification_status: str = "reliable",
    epistemic_status: str = "confirmed",
    reliability_level: str = "reliable",
) -> MetricEvidence:
    return MetricEvidence(
        metric_evidence_id=evidence_id,
        source_kind="financial_engine_metric",
        entity_id=entity_id,  # type: ignore[arg-type]
        category="synthetic_category",
        metric_code=metric_code,
        metric_label="synthetic metric",
        fiscal_year=fiscal_year,  # type: ignore[arg-type]
        metric_value="synthetic value",
        unit="synthetic unit",
        formula="synthetic formula",
        numerator_observation_ids=numerator_observation_ids,
        denominator_observation_ids=denominator_observation_ids,
        document="synthetic_source",
        page_number=None,
        section="synthetic section",
        reliability_level=reliability_level,
        verification_status=verification_status,
        epistemic_status=epistemic_status,
        reservations=(),
    )


def _package(
    requested_metrics: tuple[str, ...],
    *,
    observations: tuple[ObservationEvidence, ...] = (),
    metrics: tuple[MetricEvidence, ...] = (),
) -> EvidencePackage:
    intent = ClassifiedIntent(
        question_type=QTYPE_FINANCIAL_METRIC,
        entity=ENTITY_ID,
        entity_status="resolved",
        fiscal_years=(FISCAL_YEAR,),
        out_of_scope_years=(),
        requested_metrics=requested_metrics,
        requested_observation_codes=(),
        requested_calculated_codes=(),
        required_sources=(),
        requires_calculation=False,
        requires_cross_source_analysis=False,
        classification_confidence=1.0,
        unresolved_terms=(),
        is_ambiguous=False,
        ambiguity_reasons=(),
        is_causal_question=False,
        is_evaluative_claim=False,
        evaluative_claim_polarity="",
    )
    routing = RoutingPlan(
        question_type=QTYPE_FINANCIAL_METRIC,
        consult_financial_observations=True,
        consult_financial_metrics=True,
        consult_financial_analysis=False,
        consult_validation_checks=False,
        consult_primary_documents=False,
        consult_analytical_findings=False,
        primary_top_k=0,
        analytical_top_k=0,
        target_fiscal_years=(FISCAL_YEAR,),
        include_comparative_years=False,
        primary_section_hints=(),
        routing_rationale=(),
        prohibitions=(),
    )
    retrieval = RetrievalBundle(
        primary_query_executed=False,
        primary_no_relevant_result=True,
        primary_abstention_reason="synthetic_fixture",
        primary_passages=(),
        analytical_query_executed=False,
        analytical_no_relevant_result=True,
        analytical_abstention_reason="synthetic_fixture",
        analytical_passages=(),
    )
    return EvidencePackage(
        question_id="SYNTH-REQUEST-001",
        original_question="Synthetic question",
        classified_intent=intent,
        routing_plan=routing,
        retrieval_results=retrieval,
        financial_observations=observations,
        calculated_metrics=metrics,
        analytical_findings=(),
        source_references=(),
        sensitivity_flags=(),
        contradictions=(),
        missing_information=(),
        answerability_status=ANSWERABILITY_FULL,
        answerability_justification="synthetic fixture",
        epistemic_summary={},
        non_asserted_claims=(),
    )


def test_catalogue_api_returns_existing_definition_and_stable_version() -> None:
    catalogue = MetricConceptCatalogue()
    revenue = catalogue.get("revenue")

    assert revenue.concept_key == "revenue"
    assert revenue.observation_codes == ("revenue", "revenue_statement", "revenue_change", "revenue_change_pct")
    assert catalogue.entry("revenue").patterns
    assert catalogue.version.startswith("sha256:")
    assert catalogue.version == MetricConceptCatalogue().version
    memberships = catalogue.concepts_for_code("revenue", evidence_family="observation")
    assert [item.concept_key for item in memberships] == ["revenue"]
    assert memberships[0].declared_role is None


def test_catalogue_version_changes_when_its_definition_changes() -> None:
    from financial_qa.question_classifier import CONCEPT_CATALOGUE

    first_patterns, first_ref = CONCEPT_CATALOGUE[0]
    changed_ref = replace(first_ref, label_fr=f"{first_ref.label_fr} (version synthétique)")
    changed_catalogue = ((first_patterns, changed_ref), *CONCEPT_CATALOGUE[1:])

    assert MetricConceptCatalogue(changed_catalogue).version != MetricConceptCatalogue().version


def test_unknown_concept_is_rejected() -> None:
    with pytest.raises(UnknownConceptKeyError):
        MetricConceptCatalogue().get("synthetic_unknown_concept")


def test_exact_observation_membership_is_candidate_when_role_is_not_catalogued() -> None:
    result = EvidenceConceptMapper().build(
        _package(("revenue",), observations=(_observation("OBS-REV-1", "revenue"),))
    )

    assert len(result.links) == 1
    link = result.links[0]
    assert (link.evidence_id, link.concept_key, link.evidence_family) == (
        "OBS-REV-1",
        "revenue",
        "observation",
    )
    assert link.relationship_role == "unknown"
    assert link.link_status == "candidate"
    assert link.relationship_rule_id == "observation_code_membership_v1"


def test_assumed_entity_keeps_matching_evidence_as_candidate() -> None:
    package = _package(("revenue",), observations=(_observation("OBS-REV-1", "revenue"),))
    intent = replace(package.classified_intent, entity_status="assumed_single_entity_corpus")
    package = replace(package, classified_intent=intent)

    result = EvidenceConceptMapper().build(package)

    assert result.links[0].link_status == "candidate"
    assert result.entity_resolution_status == "assumed_single_entity_corpus"


def test_exact_calculated_metric_membership_can_be_confirmed() -> None:
    result = EvidenceConceptMapper().build(
        _package(("current_ratio",), metrics=(_metric("METRIC-CR-1", "current_ratio"),))
    )

    assert len(result.links) == 1
    link = result.links[0]
    assert link.relationship_role == "calculated_result"
    assert link.link_status == "confirmed"
    assert link.evidence_family == "calculated_metric"
    assert link.relationship_rule_id == "calculated_code_membership_v1"


def test_calculated_code_shared_by_catalogue_concepts_stays_candidate() -> None:
    result = EvidenceConceptMapper().build(
        _package(("ebitda_margin",), metrics=(_metric("METRIC-EBITDA-MARGIN-1", "ebitda_margin"),))
    )

    assert len(result.links) == 1
    assert result.links[0].link_status == "candidate"
    assert result.links[0].relationship_role == "calculated_result"


def test_calculated_result_and_formula_components_remain_distinct() -> None:
    observations = (
        _observation("OBS-INVENTORY-1", "inventory"),
        _observation("OBS-LIABILITIES-1", "operating_liabilities"),
    )
    metric = _metric(
        "METRIC-CR-1",
        "current_ratio",
        numerator_observation_ids=("OBS-INVENTORY-1",),
        denominator_observation_ids=("OBS-LIABILITIES-1",),
    )
    result = EvidenceConceptMapper().build(
        _package(("current_ratio",), observations=observations, metrics=(metric,))
    )

    by_role = {(link.evidence_id, link.relationship_role): link for link in result.links}
    assert by_role[("METRIC-CR-1", "calculated_result")].link_status == "confirmed"
    assert by_role[("OBS-INVENTORY-1", "component_input")].related_evidence_id == "METRIC-CR-1"
    assert by_role[("OBS-LIABILITIES-1", "component_input")].related_evidence_id == "METRIC-CR-1"
    assert all(by_role[(evidence_id, "component_input")].link_status == "confirmed" for evidence_id in (
        "OBS-INVENTORY-1",
        "OBS-LIABILITIES-1",
    ))


def test_unknown_or_wrong_observation_code_does_not_match_same_period() -> None:
    result = EvidenceConceptMapper().build(
        _package(("revenue",), observations=(_observation("OBS-NI-1", "net_income_balance"),))
    )

    assert result.links == ()
    assert any(issue.reason_code == "no_exact_catalogue_code_match" for issue in result.issues)


def test_wrong_calculated_code_for_known_concept_is_rejected() -> None:
    result = EvidenceConceptMapper().build(
        _package(("current_ratio",), metrics=(_metric("METRIC-NFD-1", "net_financial_debt"),))
    )

    assert result.links == ()
    assert any(issue.evidence_id == "METRIC-NFD-1" for issue in result.issues)


def test_unknown_code_produces_no_link() -> None:
    result = EvidenceConceptMapper().build(
        _package(("revenue",), observations=(_observation("OBS-UNKNOWN-1", "synthetic_unknown_code"),))
    )

    assert result.links == ()
    assert any(issue.reason_code == "no_exact_catalogue_code_match" for issue in result.issues)


def test_multi_concept_request_keeps_exact_concept_pairs() -> None:
    observations = (
        _observation("OBS-REV-1", "revenue"),
        _observation("OBS-NI-1", "net_income_income_statement"),
    )
    result = EvidenceConceptMapper().build(_package(("revenue", "net_income"), observations=observations))

    pairs = {(link.evidence_id, link.concept_key) for link in result.links}
    assert pairs == {("OBS-REV-1", "revenue"), ("OBS-NI-1", "net_income")}


def test_comparative_observation_keeps_scope_and_is_withheld() -> None:
    evidence = _observation(
        "OBS-REV-COMP-1",
        "revenue",
        fiscal_year=2023,
        is_primary_source=False,
        verification_status="reviewed",
        epistemic_status="conditional",
        reliability_level="reviewed",
    )
    result = EvidenceConceptMapper().build(_package(("revenue",), observations=(evidence,)))
    link = result.links[0]

    assert link.is_primary_source is False
    assert link.fiscal_year == 2023
    assert result.requested_fiscal_years == (FISCAL_YEAR,)
    assert link.epistemic_status == "conditional"
    assert link.link_status == "withheld"


@pytest.mark.parametrize(
    "evidence",
    [
        _observation(
            "OBS-REV-UNC-1",
            "revenue",
            epistemic_status="unconfirmed",
            reliability_level="isolated_unconfirmed",
        ),
        _observation("OBS-REV-REVIEW-1", "revenue", verification_status="needs_review", epistemic_status="conditional"),
    ],
)
def test_nonconfirmed_or_review_required_observation_is_withheld(evidence: ObservationEvidence) -> None:
    result = EvidenceConceptMapper().build(_package(("revenue",), observations=(evidence,)))

    assert len(result.links) == 1
    assert result.links[0].link_status == "withheld"


def test_nonreliable_calculated_metric_is_withheld() -> None:
    metric = _metric(
        "METRIC-CR-CONDITIONAL-1",
        "current_ratio",
        verification_status="conditional",
        epistemic_status="conditional",
        reliability_level="conditional",
    )

    result = EvidenceConceptMapper().build(_package(("current_ratio",), metrics=(metric,)))

    assert result.links[0].link_status == "withheld"


@pytest.mark.parametrize(
    "evidence",
    [
        _observation("OBS-REV-NO-ENTITY-1", "revenue", entity_id=None),
        _observation("OBS-REV-NO-PERIOD-1", "revenue", fiscal_year=None),
    ],
)
def test_unknown_entity_or_period_never_becomes_universal(evidence: ObservationEvidence) -> None:
    result = EvidenceConceptMapper().build(_package(("revenue",), observations=(evidence,)))

    assert len(result.links) == 1
    assert result.links[0].link_status == "withheld"
    assert result.links[0].entity_id == evidence.entity_id
    assert result.links[0].fiscal_year == evidence.fiscal_year


def test_formula_input_with_wrong_entity_is_not_linked() -> None:
    observations = (_observation("OBS-INVENTORY-1", "inventory", entity_id="OTHER_SYNTHETIC_CO"),)
    metric = _metric("METRIC-CR-1", "current_ratio", numerator_observation_ids=("OBS-INVENTORY-1",))
    result = EvidenceConceptMapper().build(
        _package(("current_ratio",), observations=observations, metrics=(metric,))
    )

    assert {(link.evidence_id, link.relationship_role) for link in result.links} == {
        ("METRIC-CR-1", "calculated_result")
    }
    assert any(issue.reason_code == "formula_source_entity_mismatch" for issue in result.issues)


def test_evidence_from_another_entity_is_excluded_from_all_links() -> None:
    observation = _observation("OBS-OTHER-ENTITY-1", "revenue", entity_id="OTHER_SYNTHETIC_CO")
    result = EvidenceConceptMapper().build(_package(("revenue",), observations=(observation,)))

    assert result.links == ()
    assert any(issue.reason_code == "evidence_entity_mismatch" for issue in result.issues)


def test_duplicate_evidence_ids_are_rejected() -> None:
    evidence = _observation("OBS-REV-1", "revenue")
    with pytest.raises(EvidenceConceptMappingError, match="dupliqué"):
        EvidenceConceptMapper().build(_package(("revenue",), observations=(evidence, evidence)))


def test_invalid_contract_ids_and_roles_are_rejected() -> None:
    with pytest.raises(EvidenceMappingContractError):
        EvidenceConceptLink(
            link_id="bad id",
            evidence_id="OBS-1",
            concept_key="revenue",
            relationship_role="unknown",
            link_status="candidate",
            relationship_origin="financial_qa_concept_catalogue",
            relationship_rule_id="observation_code_membership_v1",
            concept_catalogue_version="sha256:" + "a" * 64,
            relationship_version="evidence-concept-link-v1",
            evidence_family="observation",
            entity_id=ENTITY_ID,
            fiscal_year=FISCAL_YEAR,
            epistemic_status="confirmed",
            verification_status="reviewed",
            reliability_level="reviewed",
            is_primary_source=True,
        )
    with pytest.raises(EvidenceMappingContractError, match="statut de vérification fiable"):
        EvidenceConceptLink(
            link_id="ECL-2",
            evidence_id="OBS-1",
            concept_key="revenue",
            relationship_role="unknown",
            link_status="confirmed",
            relationship_origin="financial_qa_concept_catalogue",
            relationship_rule_id="observation_code_membership_v1",
            concept_catalogue_version="sha256:" + "a" * 64,
            relationship_version="evidence-concept-link-v1",
            evidence_family="observation",
            entity_id=ENTITY_ID,
            fiscal_year=FISCAL_YEAR,
            epistemic_status="confirmed",
            verification_status="needs_review",
            reliability_level="needs_review",
            is_primary_source=True,
        )
    with pytest.raises(EvidenceMappingContractError):
        EvidenceConceptLink(
            link_id="ECL-1",
            evidence_id="OBS-1",
            concept_key="revenue",
            relationship_role="invented_role",  # type: ignore[arg-type]
            link_status="candidate",
            relationship_origin="financial_qa_concept_catalogue",
            relationship_rule_id="observation_code_membership_v1",
            concept_catalogue_version="sha256:" + "a" * 64,
            relationship_version="evidence-concept-link-v1",
            evidence_family="observation",
            entity_id=ENTITY_ID,
            fiscal_year=FISCAL_YEAR,
            epistemic_status="confirmed",
            verification_status="reviewed",
            reliability_level="reviewed",
            is_primary_source=True,
        )


def test_duplicate_links_and_incompatible_catalogue_version_are_rejected() -> None:
    result = EvidenceConceptMapper().build(
        _package(("revenue",), observations=(_observation("OBS-REV-1", "revenue"),))
    )
    link = result.links[0]
    with pytest.raises(EvidenceMappingContractError, match="dupliqué"):
        validate_link_collection(
            (link, link),
            expected_catalogue_version=result.concept_catalogue_version,
            expected_relationship_version=result.relationship_version,
        )
    with pytest.raises(EvidenceMappingContractError, match="incompatible"):
        validate_link_collection(
            (link,),
            expected_catalogue_version="sha256:" + "0" * 64,
            expected_relationship_version=result.relationship_version,
        )
    with pytest.raises(EvidenceMappingContractError, match="tuple immuable"):
        validate_link_collection(
            [link],  # type: ignore[arg-type]
            expected_catalogue_version=result.concept_catalogue_version,
            expected_relationship_version=result.relationship_version,
        )


def test_mapping_result_rejects_links_to_unknown_sources_or_concepts() -> None:
    result = EvidenceConceptMapper().build(
        _package(("revenue",), observations=(_observation("OBS-REV-1", "revenue"),))
    )
    link = result.links[0]
    with pytest.raises(EvidenceConceptMappingError, match="preuve absente"):
        replace(result, links=(replace(link, evidence_id="OBS-MISSING-1"),))
    with pytest.raises(EvidenceConceptMappingError, match="concept non demandé"):
        replace(result, links=(replace(link, concept_key="net_income"),))


def test_mapping_result_rejects_wrong_source_family() -> None:
    result = EvidenceConceptMapper().build(
        _package(("revenue",), observations=(_observation("OBS-REV-1", "revenue"),))
    )
    with pytest.raises(EvidenceConceptMappingError, match="famille du lien"):
        replace(
            result,
            links=(
                replace(
                    result.links[0],
                    evidence_family="calculated_metric",
                    verification_status="reliable",
                    reliability_level="reliable",
                    is_primary_source=None,
                ),
            ),
        )


def test_same_inputs_produce_identical_links_and_issues() -> None:
    package = _package(
        ("current_ratio",),
        observations=(_observation("OBS-INVENTORY-1", "inventory"),),
        metrics=(_metric("METRIC-CR-1", "current_ratio", numerator_observation_ids=("OBS-INVENTORY-1",)),),
    )

    assert EvidenceConceptMapper().build(package) == EvidenceConceptMapper().build(package)


def test_catalogue_membership_does_not_expand_to_unrequested_concepts() -> None:
    # Certains codes appartiennent à plusieurs entrées ; seuls les concepts demandés sont considérés.
    package = _package(
        ("revenue",),
        observations=(_observation("OBS-REV-STATEMENT-1", "revenue_statement"),),
    )
    result = EvidenceConceptMapper().build(package)

    assert {link.concept_key for link in result.links} == {"revenue"}
    assert all(link.concept_key in result.requested_concept_keys for link in result.links)
