"""Unit tests for V2 proposals and resolutions using synthetic fixtures only."""

from __future__ import annotations

import json

import pytest

from financial_generation.abstention_v2 import (
    ProposalValidationError,
    resolve_generation_proposal,
    resolve_not_answerable_context,
    resolve_provider_failure,
    validate_proposal_authorizations,
    validate_proposal_structure,
)
from financial_generation.benchmark import FIXTURE_PATH, _budget_for, _draft_for_context, build_synthetic_package
from financial_generation.context_builder import ContextBuilder
from financial_generation.contracts import GeneratedClaim, GenerationDraft
from financial_generation.contracts_v2 import (
    CONTRACT_VERSION_V2,
    AbstentionBasis,
    AbstentionProposalV2,
    ClaimsProposalV2,
    GenerationDecision,
    PartialAbstentionAuthorization,
)
from financial_generation.validation import validate_generation_draft

TARGET_IDS = (
    "B10-POSITIVE-XOF",
    "B13-CONDITIONAL",
    "B14-UNIT-UNCERTAIN",
    "B18-LOW-OCR",
)


def _fixtures() -> dict[str, dict[str, object]]:
    document = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    return {str(item["id"]): item for item in document["scenarios"]}


def _context(scenario_id: str):
    scenario = _fixtures()[scenario_id]
    package = build_synthetic_package(scenario)
    return ContextBuilder(_budget_for(scenario)).build(
        package,
        response_language=str(scenario["response_language"]),
    ).context


def _claims_proposal(context) -> ClaimsProposalV2:
    v1 = _draft_for_context(context)
    return ClaimsProposalV2(
        response_language=v1.response_language,
        claims=v1.claims,
        uncertainties=v1.uncertainties,
        contradictions=v1.contradictions,
        limitations=v1.limitations,
    )


def _abstention_proposal(context, scenario_id: str) -> AbstentionProposalV2:
    evidence_id = context.evidence_references[0].evidence_id
    if scenario_id == "B18-LOW-OCR":
        basis = AbstentionBasis("evidence_requires_review", (evidence_id,))
    else:
        basis = AbstentionBasis("evidence_not_confirmed", (evidence_id,))
    return AbstentionProposalV2(
        response_language=context.response_language,
        limitations=(evidence_id,),
        abstention_basis=(basis,),
    )


@pytest.mark.parametrize("scenario_id", TARGET_IDS)
def test_v2_claim_proposal_resolves_from_all_four_synthetic_contexts(scenario_id: str) -> None:
    context = _context(scenario_id)
    proposal = _claims_proposal(context)

    decision = resolve_generation_proposal(context, proposal)

    assert decision.status == ("answer" if scenario_id == "B10-POSITIVE-XOF" else "partial")
    assert decision.accepted_claims
    assert decision.abstention_basis == ()
    assert decision.answerability_status == context.answerability_status


@pytest.mark.parametrize("scenario_id", TARGET_IDS[1:])
def test_partial_context_does_not_authorize_abstention_without_explicit_permit(scenario_id: str) -> None:
    context = _context(scenario_id)
    proposal = _abstention_proposal(context, scenario_id)

    decision = resolve_generation_proposal(context, proposal)

    assert decision.status == "rejected"
    assert decision.rejection_codes == ("abstention_not_authorized",)


@pytest.mark.parametrize("scenario_id", TARGET_IDS[1:])
def test_explicit_request_scoped_permit_allows_only_matching_supported_abstention(scenario_id: str) -> None:
    context = _context(scenario_id)
    proposal = _abstention_proposal(context, scenario_id)
    permit = PartialAbstentionAuthorization(context.request_id, proposal.abstention_basis)

    decision = resolve_generation_proposal(
        context,
        proposal,
        partial_abstention_authorization=permit,
    )

    assert decision.status == "abstain"
    assert decision.accepted_claims == ()
    assert decision.abstention_basis == proposal.abstention_basis


def test_full_answerable_context_rejects_provider_abstention() -> None:
    context = _context("B10-POSITIVE-XOF")
    proposal = _abstention_proposal(context, "B10-POSITIVE-XOF")
    permit = PartialAbstentionAuthorization(context.request_id, proposal.abstention_basis)

    decision = resolve_generation_proposal(
        context,
        proposal,
        partial_abstention_authorization=permit,
    )

    assert decision.status == "rejected"
    assert decision.rejection_codes == ("abstention_not_authorized",)


def test_abstention_reason_reference_in_wrong_family_is_rejected() -> None:
    context = _context("B13-CONDITIONAL")
    evidence_id = context.evidence_references[0].evidence_id
    basis = AbstentionBasis("missing_information", (evidence_id,))
    proposal = AbstentionProposalV2(
        response_language=context.response_language,
        uncertainties=(evidence_id,),
        abstention_basis=(basis,),
    )
    permit = PartialAbstentionAuthorization(context.request_id, proposal.abstention_basis)

    decision = resolve_generation_proposal(
        context,
        proposal,
        partial_abstention_authorization=permit,
    )

    assert decision.status == "rejected"
    assert decision.rejection_codes == ("reference_authorization_failed",)


def test_review_code_requires_needs_review_metadata_and_current_limitation_allowlist() -> None:
    context = _context("B13-CONDITIONAL")
    evidence_id = context.evidence_references[0].evidence_id
    basis = AbstentionBasis("evidence_requires_review", (evidence_id,))
    proposal = AbstentionProposalV2(
        response_language=context.response_language,
        limitations=(evidence_id,),
        abstention_basis=(basis,),
    )
    permit = PartialAbstentionAuthorization(context.request_id, proposal.abstention_basis)

    decision = resolve_generation_proposal(
        context,
        proposal,
        partial_abstention_authorization=permit,
    )

    assert decision.status == "rejected"
    assert decision.rejection_codes == ("reference_authorization_failed",)


@pytest.mark.parametrize(
    ("scenario_id", "basis_code", "field_name"),
    [
        ("B05-MISSING-PARTIAL", "missing_information", "uncertainties"),
        ("B04-CONTRADICTION", "unresolved_contradiction", "contradictions"),
    ],
)
def test_gap_and_contradiction_bases_use_only_their_exact_reference_families(
    scenario_id: str,
    basis_code: str,
    field_name: str,
) -> None:
    context = _context(scenario_id)
    reference_ids = (
        context.missing_information_ids if field_name == "uncertainties" else context.contradiction_ids
    )
    basis = AbstentionBasis(basis_code, reference_ids)  # type: ignore[arg-type]
    proposal = AbstentionProposalV2(
        response_language=context.response_language,
        uncertainties=reference_ids if field_name == "uncertainties" else (),
        contradictions=reference_ids if field_name == "contradictions" else (),
        abstention_basis=(basis,),
    )
    permit = PartialAbstentionAuthorization(context.request_id, proposal.abstention_basis)

    decision = resolve_generation_proposal(
        context,
        proposal,
        partial_abstention_authorization=permit,
    )

    assert decision.status == "abstain"
    assert decision.abstention_basis == (basis,)


def test_unknown_reference_in_abstention_basis_is_rejected() -> None:
    context = _context("B13-CONDITIONAL")
    basis = AbstentionBasis("evidence_not_confirmed", ("UNKNOWN-SYNTHETIC-REF",))
    proposal = AbstentionProposalV2(
        response_language=context.response_language,
        limitations=("UNKNOWN-SYNTHETIC-REF",),
        abstention_basis=(basis,),
    )
    permit = PartialAbstentionAuthorization(context.request_id, proposal.abstention_basis)

    decision = resolve_generation_proposal(
        context,
        proposal,
        partial_abstention_authorization=permit,
    )

    assert decision.status == "rejected"
    assert decision.rejection_codes == ("reference_authorization_failed",)


def test_all_claims_rejected_produces_rejected_not_abstain() -> None:
    context = _context("B13-CONDITIONAL")
    evidence_id = context.evidence_references[0].evidence_id
    invalid_claim = GeneratedClaim(
        claim_id="CLAIM-BAD-CONDITIONAL",
        claim_type="published_fact",
        content="La preuve est confirmée.",
        evidence_ids=(evidence_id,),
    )
    proposal = ClaimsProposalV2(
        response_language=context.response_language,
        claims=(invalid_claim,),
    )

    decision = resolve_generation_proposal(context, proposal)

    assert decision.status == "rejected"
    assert decision.rejection_codes == ("claims_validation_failed",)
    assert decision.abstention_basis == ()


def test_mixed_claim_validation_keeps_only_accepted_claims_and_resolves_partial() -> None:
    context = _context("B10-POSITIVE-XOF")
    evidence_id = context.evidence_references[0].evidence_id
    valid_claim = GeneratedClaim(
        claim_id="CLAIM-VALID-SYNTH",
        claim_type="published_fact",
        content="Une observation publiée est disponible.",
        evidence_ids=(evidence_id,),
    )
    rejected_claim = GeneratedClaim(
        claim_id="CLAIM-WRONG-KIND-SYNTH",
        claim_type="analytical_finding",
        content="Un constat analytique est disponible.",
        evidence_ids=(evidence_id,),
    )
    proposal = ClaimsProposalV2(
        response_language=context.response_language,
        claims=(valid_claim, rejected_claim),
    )

    decision = resolve_generation_proposal(context, proposal)

    assert decision.status == "partial"
    assert tuple(claim.claim_id for claim in decision.accepted_claims) == (valid_claim.claim_id,)
    assert decision.rejection_codes == ("claims_validation_failed",)


def test_provider_failure_is_rejected_not_successful_abstention() -> None:
    context = _context("B14-UNIT-UNCERTAIN")

    decision = resolve_provider_failure(context, "provider_timeout")

    assert decision.status == "rejected"
    assert decision.rejection_codes == ("provider_timeout",)
    assert decision.abstention_basis == ()


def test_not_answerable_uses_system_abstention_without_provider_proposal() -> None:
    scenario = next(item for item in _fixtures().values() if item["answerability"] == "not_answerable")
    context = ContextBuilder(_budget_for(scenario)).build(
        build_synthetic_package(scenario),
        response_language=str(scenario["response_language"]),
    ).context

    decision = resolve_not_answerable_context(context)

    assert decision.status == "abstain"
    assert decision.answerability_status == "not_answerable"
    assert decision.accepted_claims == ()


def test_v2_branch_structure_and_closed_codes() -> None:
    context = _context("B10-POSITIVE-XOF")
    proposal = _claims_proposal(context)

    validate_proposal_structure(proposal)
    checked = validate_proposal_authorizations(context, proposal)

    assert proposal.contract_version == CONTRACT_VERSION_V2
    assert checked.valid
    with pytest.raises(ValueError, match="au moins une claim"):
        ClaimsProposalV2(response_language="fr", claims=())
    with pytest.raises(ValueError, match="au moins une base"):
        AbstentionProposalV2(response_language="fr", abstention_basis=())
    with pytest.raises(ValueError, match="Code de base"):
        AbstentionBasis("invented_reason", ("EV-1",))  # type: ignore[arg-type]
    with pytest.raises(ProposalValidationError):
        validate_proposal_structure(object())


def test_wrong_request_permit_cannot_authorize_abstention() -> None:
    context = _context("B14-UNIT-UNCERTAIN")
    proposal = _abstention_proposal(context, "B14-UNIT-UNCERTAIN")
    permit = PartialAbstentionAuthorization("another-request", proposal.abstention_basis)

    decision = resolve_generation_proposal(
        context,
        proposal,
        partial_abstention_authorization=permit,
    )

    assert decision.status == "rejected"
    assert decision.rejection_codes == ("abstention_not_authorized",)


def test_generation_decision_rejects_invalid_terminal_shapes() -> None:
    context = _context("B10-POSITIVE-XOF")

    with pytest.raises(ValueError, match="claims acceptées"):
        GenerationDecision(
            request_id=context.request_id,
            status="answer",
            answerability_status=context.answerability_status,
            response_language=context.response_language,
        )
    with pytest.raises(ValueError, match="codes de rejet"):
        GenerationDecision(
            request_id=context.request_id,
            status="rejected",
            answerability_status=context.answerability_status,
            response_language=context.response_language,
        )


def test_v1_contract_and_validator_remain_usable() -> None:
    context = _context("B10-POSITIVE-XOF")
    v1_draft: GenerationDraft = _draft_for_context(context)

    validate_generation_draft(context, v1_draft)
    assert isinstance(v1_draft, GenerationDraft)

