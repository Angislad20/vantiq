"""Authorization checks and deterministic resolution for Generation V2."""

from __future__ import annotations

from dataclasses import dataclass

from financial_generation.contracts import (
    ANSWERABILITY_FULL,
    ANSWERABILITY_NONE,
    ANSWERABILITY_PARTIAL,
    FinancialContext,
    GenerationDraft,
)
from financial_generation.contracts_v2 import (
    AbstentionBasis,
    AbstentionProposalV2,
    ClaimsProposalV2,
    DecisionRejectionCode,
    GenerationDecision,
    PartialAbstentionAuthorization,
    ProviderProposalV2,
)
from financial_generation.output_validator import OutputValidationResult, OutputValidator
from financial_generation.validation import GenerationValidationError, validate_generation_draft


class ProposalValidationError(ValueError):
    """Safe V2 validation diagnostic containing codes and field names only."""

    def __init__(self, code: str, field_name: str = "") -> None:
        self.code = code
        self.field_name = field_name
        super().__init__(code if not field_name else f"{code}:{field_name}")

    def __str__(self) -> str:
        return self.code if not self.field_name else f"{self.code}:{self.field_name}"


@dataclass(frozen=True)
class ProposalValidation:
    """Validation result for a V2 proposal; raw text and IDs are not copied here."""

    valid: bool
    error_codes: tuple[str, ...] = ()
    error_fields: tuple[str, ...] = ()
    output_validation: OutputValidationResult | None = None


def validate_proposal_structure(proposal: object) -> None:
    """Validate the discriminated proposal branch without consulting a context.

    The frozen branch models enforce their own invariants at construction. This
    function is still useful at parser boundaries, where an untyped object can
    arrive before it is converted to a V2 dataclass.
    """

    if not isinstance(proposal, (ClaimsProposalV2, AbstentionProposalV2)):
        raise ProposalValidationError("proposal_structure_invalid")
    if proposal.contract_version != "vantiq-financial-generation-2.0.0":
        raise ProposalValidationError("proposal_contract_version_invalid")
    if proposal.proposal_kind == "claims":
        if not proposal.claims or proposal.abstention_basis:
            raise ProposalValidationError("proposal_structure_invalid")
    elif proposal.proposal_kind == "abstain":
        if proposal.claims or not proposal.abstention_basis:
            raise ProposalValidationError("proposal_structure_invalid")
    else:  # Vérifier aussi les instances potentiellement altérées manuellement.
        raise ProposalValidationError("proposal_structure_invalid")


def _eligible_limitation_ids(context: FinancialContext) -> frozenset[str]:
    """Mirror the existing OutputValidator limitation predicate exactly."""

    return frozenset(
        item.evidence_id
        for item in context.evidence_references
        if item.evidence_kind in {"missing_information", "contradiction"}
        or item.epistemic_status != "confirmed"
        or bool(item.reservations)
    )


def validate_proposal_authorizations(
    context: FinancialContext,
    proposal: ProviderProposalV2,
) -> ProposalValidation:
    """Validate field-family IDs and, for claims, reuse the V1 financial gates.

    V1 contracts are adapted in memory only; no V1 object or validator is
    modified. Abstention references are checked against strict subsets of the
    context's existing IDs.
    """

    try:
        validate_proposal_structure(proposal)
    except ProposalValidationError as exc:
        return ProposalValidation(False, (exc.code,), (exc.field_name,) if exc.field_name else ())

    if proposal.response_language != context.response_language:
        return ProposalValidation(False, ("proposal_language_mismatch",), ("response_language",))
    if context.answerability_status == ANSWERABILITY_NONE:
        return ProposalValidation(False, ("answerability_mismatch",), ("answerability_status",))

    if isinstance(proposal, ClaimsProposalV2):
        adapter_draft = GenerationDraft(
            answer="\n".join(claim.content for claim in proposal.claims),
            response_language=proposal.response_language,
            claims=proposal.claims,
            uncertainties=proposal.uncertainties,
            contradictions=proposal.contradictions,
            limitations=proposal.limitations,
        )
        try:
            validate_generation_draft(context, adapter_draft)
        except GenerationValidationError as exc:
            message = str(exc)
            code = (
                "reference_authorization_failed"
                if message.startswith(("Unknown evidence IDs:", "Unknown value references:",
                                       "Unknown uncertainties references:",
                                       "Unknown contradictions references:",
                                       "Unknown limitations references:",
                                       "Unknown or unauthorized metric reference."))
                else "claims_validation_failed"
            )
            return ProposalValidation(False, (code,))
        except (TypeError, ValueError):
            return ProposalValidation(False, ("proposal_structure_invalid",))

        output_validation = OutputValidator().validate(context, adapter_draft)
        if not output_validation.valid:
            return ProposalValidation(
                False,
                ("claims_validation_failed",),
                output_validation=output_validation,
            )
        return ProposalValidation(True, output_validation=output_validation)

    return _validate_abstention_authorizations(context, proposal)


def _validate_abstention_authorizations(
    context: FinancialContext,
    proposal: AbstentionProposalV2,
) -> ProposalValidation:
    allowed_by_field = {
        "uncertainties": set(context.missing_information_ids),
        "contradictions": set(context.contradiction_ids),
        "limitations": set(context.allowed_evidence_ids) & set(_eligible_limitation_ids(context)),
    }
    fields = {
        "uncertainties": proposal.uncertainties,
        "contradictions": proposal.contradictions,
        "limitations": proposal.limitations,
    }
    for field_name, values in fields.items():
        if not set(values).issubset(allowed_by_field[field_name]):
            return ProposalValidation(False, ("reference_authorization_failed",), (field_name,))

    # Conserver chaque lacune et contradiction critique ; une référence ne
    # change jamais implicitement de catégorie.
    if not set(context.missing_information_ids).issubset(proposal.uncertainties):
        return ProposalValidation(False, ("reference_authorization_failed",), ("uncertainties",))
    if not set(context.contradiction_ids).issubset(proposal.contradictions):
        return ProposalValidation(False, ("reference_authorization_failed",), ("contradictions",))

    evidence_by_id = {item.evidence_id: item for item in context.evidence_references}
    for basis in proposal.abstention_basis:
        if basis.code == "missing_information":
            allowed_ids = set(context.missing_information_ids)
            required_field = set(proposal.uncertainties)
        elif basis.code == "unresolved_contradiction":
            allowed_ids = set(context.contradiction_ids)
            required_field = set(proposal.contradictions)
        elif basis.code == "evidence_not_confirmed":
            allowed_ids = {
                evidence_id
                for evidence_id in _eligible_limitation_ids(context)
                if (
                    evidence_by_id[evidence_id].epistemic_status != "confirmed"
                    or bool(evidence_by_id[evidence_id].reservations)
                )
            }
            required_field = set(proposal.limitations)
        else:  # evidence_requires_review
            allowed_ids = {
                evidence_id
                for evidence_id in _eligible_limitation_ids(context)
                if evidence_by_id[evidence_id].verification_status == "needs_review"
            }
            required_field = set(proposal.limitations)

        references = set(basis.reference_ids)
        if not references.issubset(allowed_ids) or not references.issubset(required_field):
            return ProposalValidation(False, ("reference_authorization_failed",), ("abstention_basis",))

    return ProposalValidation(True)


def resolve_generation_proposal(
    context: FinancialContext,
    proposal: ProviderProposalV2 | object,
    *,
    partial_abstention_authorization: PartialAbstentionAuthorization | None = None,
) -> GenerationDecision:
    """Validate a provider proposal and derive a VANTIQ-owned final decision.

    A partial QA verdict alone never authorizes abstention. The trusted caller
    must supply a request-scoped authorization whose basis exactly matches the
    proposal and whose references pass the context-family checks.
    """

    try:
        validate_proposal_structure(proposal)
    except ProposalValidationError as exc:
        return _rejected(context, (exc.code,))

    if context.answerability_status == ANSWERABILITY_NONE:
        return _rejected(context, ("answerability_mismatch",))

    if isinstance(proposal, ClaimsProposalV2):
        checked = validate_proposal_authorizations(context, proposal)
        if not checked.valid or checked.output_validation is None:
            code: DecisionRejectionCode = (
                "proposal_language_mismatch"
                if "proposal_language_mismatch" in checked.error_codes
                else "reference_authorization_failed"
                if "reference_authorization_failed" in checked.error_codes
                else "claims_validation_failed"
            )
            return _rejected(context, (code,))

        validation = checked.output_validation
        accepted = validation.accepted_claims
        if not accepted:
            return _rejected(context, ("no_claims_accepted",))
        rejected_codes = (
            ("claims_validation_failed",) if validation.rejected_claims else ()
        )
        status = (
            "answer"
            if context.answerability_status == ANSWERABILITY_FULL and not validation.rejected_claims
            else "partial"
        )
        return GenerationDecision(
            request_id=context.request_id,
            status=status,
            answerability_status=context.answerability_status,
            response_language=context.response_language,
            accepted_claims=accepted,
            rejection_codes=rejected_codes,
        )

    if context.answerability_status != ANSWERABILITY_PARTIAL:
        return _rejected(context, ("abstention_not_authorized",))

    authorization = partial_abstention_authorization
    if (
        authorization is None
        or authorization.request_id != context.request_id
        or authorization.basis != proposal.abstention_basis
    ):
        return _rejected(context, ("abstention_not_authorized",))

    checked = validate_proposal_authorizations(context, proposal)
    if not checked.valid:
        code: DecisionRejectionCode = (
            "proposal_language_mismatch"
            if "proposal_language_mismatch" in checked.error_codes
            else "reference_authorization_failed"
        )
        return _rejected(context, (code,))

    return GenerationDecision(
        request_id=context.request_id,
        status="abstain",
        answerability_status=context.answerability_status,
        response_language=context.response_language,
        abstention_basis=proposal.abstention_basis,
    )


def resolve_not_answerable_context(context: FinancialContext) -> GenerationDecision:
    """Create the existing deterministic abstention without contacting a provider."""

    if context.answerability_status != ANSWERABILITY_NONE:
        raise ValueError("Cette résolution système est réservée à not_answerable.")
    bases: list[AbstentionBasis] = []
    if context.missing_information_ids:
        bases.append(AbstentionBasis("missing_information", context.missing_information_ids))
    if context.contradiction_ids:
        bases.append(AbstentionBasis("unresolved_contradiction", context.contradiction_ids))
    return GenerationDecision(
        request_id=context.request_id,
        status="abstain",
        answerability_status=context.answerability_status,
        response_language=context.response_language,
        abstention_basis=tuple(bases),
    )


def resolve_provider_failure(
    context: FinancialContext,
    failure_code: DecisionRejectionCode,
) -> GenerationDecision:
    """Keep provider/technical failures out of the successful abstention path."""

    if context.answerability_status == ANSWERABILITY_NONE:
        raise ValueError("Aucun provider ne doit être appelé pour un contexte not_answerable.")
    if failure_code not in (
        "provider_error",
        "provider_timeout",
        "provider_unavailable",
        "context_not_usable",
        "context_budget_exceeded",
    ):
        raise ValueError("failure_code doit être un code technique autorisé.")
    return _rejected(context, (failure_code,))


def _rejected(
    context: FinancialContext,
    codes: tuple[DecisionRejectionCode, ...],
) -> GenerationDecision:
    return GenerationDecision(
        request_id=context.request_id,
        status="rejected",
        answerability_status=context.answerability_status,
        response_language=context.response_language,
        rejection_codes=tuple(dict.fromkeys(codes)),
    )

